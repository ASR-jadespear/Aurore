from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Annotated, Protocol

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel

MEDICAL_BILINGUAL_PROMPT = (
    "জ্বর, মাথা ব্যথা, কাশি, সর্দি, চোখ ব্যথা, ঝাপসা দেখা, চশমা, ত্বকের সমস্যা, চুলকানি, র‍্যাশ, "
    "বুকে ব্যথা, শ্বাসকষ্ট, পেট ব্যথা, fever, headache, cough, itchy skin, rash, blurry vision, "
    "chest pain, tablet, mg, prescription"
)

ALLOWED_AUDIO_MIME_TYPES = {
    "audio/webm",
    "audio/mp4",
    "audio/x-m4a",
    "audio/m4a",
    "audio/ogg",
    "audio/wav",
    "audio/x-wav",
    "audio/mpeg",
    "video/webm",
}

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB safety cap


class TranscribeResponse(BaseModel):
    transcript: str
    detected_language: str
    language_probability: float | None = None
    duration_ms: int
    asr_model: str


@dataclass(frozen=True)
class TranscriptionOutput:
    transcript: str
    detected_language: str
    language_probability: float | None
    asr_model: str


class ASRTranscriber(Protocol):
    model_name: str
    device: str
    compute_type: str

    @property
    def is_loaded(self) -> bool: ...

    def transcribe(self, wav_path: Path, *, language: str | None = None) -> TranscriptionOutput: ...


class FasterWhisperTranscriber:
    """Thread-safe lazy loader around faster-whisper (CTranslate2)."""

    def __init__(
        self,
        *,
        model_name: str = "large-v3-turbo",
        device: str = "cuda",
        compute_type: str = "int8",
        beam_size: int = 3,
    ):
        self.model_name = model_name
        self.device = device
        self.compute_type = compute_type
        self.beam_size = beam_size
        self._lock = threading.Lock()
        self._model = None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def _ensure_model(self):
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel  # type: ignore[import-not-found]

                self._model = WhisperModel(
                    self.model_name,
                    device=self.device,
                    compute_type=self.compute_type,
                )
        return self._model

    def transcribe(self, wav_path: Path, *, language: str | None = None) -> TranscriptionOutput:
        model = self._ensure_model()
        lang_arg = language if language in ("en", "bn") else None
        segments, info = model.transcribe(
            str(wav_path),
            language=lang_arg,
            beam_size=self.beam_size,
            vad_filter=True,
            initial_prompt=MEDICAL_BILINGUAL_PROMPT,
        )
        text = " ".join(segment.text.strip() for segment in segments if segment.text and segment.text.strip()).strip()
        detected = getattr(info, "language", None) or (lang_arg or "en")
        prob = getattr(info, "language_probability", None)
        return TranscriptionOutput(
            transcript=text,
            detected_language=str(detected),
            language_probability=round(float(prob), 4) if prob is not None else None,
            asr_model=f"faster-whisper-{self.model_name}",
        )


def normalize_content_type(content_type: str | None) -> str:
    if not content_type:
        return "application/octet-stream"
    return content_type.split(";", 1)[0].strip().lower()


def normalize_to_16k_wav(input_path: Path, output_path: Path, *, timeout_seconds: float = 20.0) -> None:
    """Convert any mobile WebM/Opus or iOS MP4/AAC clip into canonical 16kHz mono PCM WAV."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise HTTPException(503, "FFmpeg is not installed on the ASR worker.")

    cmd = [
        ffmpeg_bin,
        "-nostdin",
        "-y",
        "-i",
        str(input_path),
        "-ar",
        "16000",
        "-ac",
        "1",
        "-c:a",
        "pcm_s16le",
        str(output_path),
    ]
    try:
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(422, "Audio normalization timed out.") from exc

    if completed.returncode != 0 or not output_path.exists() or output_path.stat().st_size <= 44:
        raise HTTPException(422, "Uploaded file could not be decoded as valid audio.")


def build_default_transcriber() -> FasterWhisperTranscriber:
    model_name = os.getenv("ASR_MODEL_NAME", "large-v3-turbo").strip() or "large-v3-turbo"
    device = os.getenv("ASR_DEVICE", "cuda").strip() or "cuda"
    compute_type = os.getenv("ASR_COMPUTE_TYPE", "int8").strip() or "int8"
    try:
        beam_size = max(1, min(5, int(os.getenv("ASR_BEAM_SIZE", "3"))))
    except ValueError:
        beam_size = 3
    return FasterWhisperTranscriber(
        model_name=model_name,
        device=device,
        compute_type=compute_type,
        beam_size=beam_size,
    )


def create_app(transcriber: ASRTranscriber | None = None) -> FastAPI:
    active_transcriber = transcriber if transcriber is not None else build_default_transcriber()
    app = FastAPI(title="Aurore PC 2 Voice ASR Worker")
    app.state.transcriber = active_transcriber

    @app.get("/healthz")
    def healthz(request: Request):
        engine: ASRTranscriber = request.app.state.transcriber
        return {
            "status": "ok",
            "model": engine.model_name,
            "device": engine.device,
            "compute_type": engine.compute_type,
            "ffmpeg_available": bool(shutil.which("ffmpeg")),
            "model_loaded": engine.is_loaded,
        }

    @app.post("/transcribe", response_model=TranscribeResponse)
    async def transcribe(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        language: Annotated[str | None, Form()] = None,
    ):
        normalized_mime = normalize_content_type(file.content_type)
        if normalized_mime not in ALLOWED_AUDIO_MIME_TYPES:
            raise HTTPException(415, f"Unsupported audio MIME type: {normalized_mime}")

        raw_bytes = await file.read(MAX_UPLOAD_BYTES + 1)
        if not raw_bytes:
            raise HTTPException(422, "Uploaded audio file is empty.")
        if len(raw_bytes) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "Uploaded audio file exceeds 10 MB limit.")

        suffix = Path(file.filename or "clip.webm").suffix.lower()
        if suffix not in {".webm", ".mp4", ".m4a", ".ogg", ".wav", ".mp3"}:
            suffix = ".webm"

        started = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix="aurore-asr-") as tmpdir:
            tmp_path = Path(tmpdir)
            raw_path = tmp_path / f"input{suffix}"
            wav_path = tmp_path / "normalized_16k.wav"
            raw_path.write_bytes(raw_bytes)

            normalize_to_16k_wav(raw_path, wav_path)

            engine: ASRTranscriber = request.app.state.transcriber
            lang_hint = language.strip().lower() if language else None
            output = engine.transcribe(wav_path, language=lang_hint)

        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
        return TranscribeResponse(
            transcript=output.transcript,
            detected_language=output.detected_language,
            language_probability=output.language_probability,
            duration_ms=elapsed_ms,
            asr_model=output.asr_model,
        )

    return app


app = create_app()
