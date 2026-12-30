from dataclasses import dataclass
import os

from fastapi import HTTPException
import httpx

from . import schemas as s
from .inference import CircuitBreaker

ALLOWED_AUDIO_MIME_TYPES = {
    "audio/webm",
    "audio/mp4",
    "audio/x-m4a",
    "audio/m4a",
    "audio/ogg",
    "audio/wav",
    "audio/x-wav",
    "audio/mpeg",
    "video/webm",  # Some browsers emit video/webm container for Opus recordings.
}

MAX_AUDIO_BYTES = 5 * 1024 * 1024  # 5 MB mobile voice clip limit


@dataclass(frozen=True)
class ASRConfig:
    base_url: str | None
    timeout_seconds: float = 25.0
    max_bytes: int = MAX_AUDIO_BYTES

    @classmethod
    def from_env(cls) -> "ASRConfig":
        raw_url = os.getenv("ASR_BASE_URL", "").strip()
        raw_timeout = os.getenv("ASR_TIMEOUT_SECONDS", "25").strip()
        try:
            timeout = max(2.0, min(60.0, float(raw_timeout)))
        except ValueError:
            timeout = 25.0
        return cls(
            base_url=raw_url.rstrip("/") if raw_url else None,
            timeout_seconds=timeout,
        )


def normalize_content_type(content_type: str | None) -> str:
    if not content_type:
        return "application/octet-stream"
    return content_type.split(";", 1)[0].strip().lower()


def validate_audio_upload(payload: bytes, content_type: str | None, *, max_bytes: int = MAX_AUDIO_BYTES) -> str:
    if not payload:
        raise HTTPException(422, "Uploaded audio clip is empty.")
    if len(payload) > max_bytes:
        raise HTTPException(413, f"Audio clip exceeds the {max_bytes // (1024 * 1024)} MB limit.")
    normalized = normalize_content_type(content_type)
    if normalized not in ALLOWED_AUDIO_MIME_TYPES:
        raise HTTPException(415, f"Unsupported audio MIME type: {normalized}")
    return normalized


class ASRClient:
    """HTTP adapter for PC 2's standalone faster-whisper ASR worker service."""

    def __init__(
        self,
        config: ASRConfig | None = None,
        *,
        circuit_breaker: CircuitBreaker | None = None,
        transport: httpx.BaseTransport | None = None,
    ):
        self.config = config or ASRConfig.from_env()
        self.circuit_breaker = circuit_breaker or CircuitBreaker()
        self._transport = transport

    @property
    def configured(self) -> bool:
        return bool(self.config.base_url)

    def probe_health(self) -> tuple[bool, str]:
        if not self.configured:
            return False, "ASR_BASE_URL not configured (typing input active)"
        if self.circuit_breaker.is_open():
            return False, "ASR circuit breaker open after repeated errors"
        try:
            with httpx.Client(timeout=2.0, transport=self._transport) as client:
                res = client.get(f"{self.config.base_url}/healthz")
                if res.status_code < 400:
                    return True, "Reachable (faster-whisper ready)"
                return False, f"ASR responded HTTP {res.status_code}"
        except httpx.HTTPError:
            return False, "ASR worker unreachable"

    def transcribe(
        self,
        *,
        audio_bytes: bytes,
        filename: str,
        content_type: str | None,
        language: str | None = None,
    ) -> s.VoiceTranscribeResponse:
        normalized_mime = validate_audio_upload(audio_bytes, content_type, max_bytes=self.config.max_bytes)

        if not self.configured:
            raise HTTPException(
                503,
                "Voice transcription service (ASR_BASE_URL) is not configured. Type your symptoms directly instead.",
            )
        if self.circuit_breaker.is_open():
            raise HTTPException(
                503,
                "Voice transcription service is temporarily paused after repeated errors. Type your symptoms directly.",
            )

        safe_filename = (filename or "recording.webm").replace("/", "_").replace("\\", "_")[:120]
        form_data: dict[str, str] = {}
        if language and language in ("en", "bn", "auto"):
            form_data["language"] = language

        try:
            with httpx.Client(timeout=self.config.timeout_seconds, transport=self._transport) as client:
                response = client.post(
                    f"{self.config.base_url}/transcribe",
                    files={"file": (safe_filename, audio_bytes, normalized_mime)},
                    data=form_data,
                )
        except httpx.TimeoutException as exc:
            self.circuit_breaker.record_failure()
            raise HTTPException(503, "Voice transcription timed out. Please retry or type your symptoms.") from exc
        except httpx.HTTPError as exc:
            self.circuit_breaker.record_failure()
            raise HTTPException(503, "Voice transcription worker is unreachable. Type your symptoms directly.") from exc

        if response.status_code >= 500:
            self.circuit_breaker.record_failure()
            raise HTTPException(503, "Voice transcription worker encountered an internal error.")
        if response.status_code >= 400:
            detail = "Audio clip could not be transcribed."
            try:
                body = response.json()
                if isinstance(body, dict) and isinstance(body.get("detail"), str):
                    detail = body["detail"]
            except ValueError:
                pass
            raise HTTPException(response.status_code, detail)

        try:
            payload = response.json()
            result = s.VoiceTranscribeResponse.model_validate({
                "transcript": str(payload.get("transcript", "")).strip(),
                "detected_language": str(payload.get("detected_language") or payload.get("detectedLanguage") or "en"),
                "language_probability": payload.get("language_probability", payload.get("languageProbability")),
                "duration_ms": int(payload.get("duration_ms", payload.get("durationMs", 0))),
                "asr_model": str(payload.get("asr_model") or payload.get("asrModel") or "faster-whisper"),
            })
        except Exception as exc:
            self.circuit_breaker.record_failure()
            raise HTTPException(503, "Voice transcription worker returned an unexpected response.") from exc

        if not result.transcript:
            raise HTTPException(422, "No speech was detected in the recording. Please try speaking clearly or type below.")

        self.circuit_breaker.record_success()
        return result
