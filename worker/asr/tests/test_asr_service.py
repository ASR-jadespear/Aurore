import io
from pathlib import Path
import struct
import sys
import wave

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import TranscriptionOutput, create_app  # noqa: E402


class RecordingStubTranscriber:
    model_name = "stub-large-v3-turbo"
    device = "cpu"
    compute_type = "int8"

    def __init__(self):
        self.calls: list[dict] = []

    @property
    def is_loaded(self) -> bool:
        return True

    def transcribe(self, wav_path: Path, *, language: str | None = None) -> TranscriptionOutput:
        with wave.open(str(wav_path), "rb") as wav_file:
            self.calls.append({
                "channels": wav_file.getnchannels(),
                "sample_rate": wav_file.getframerate(),
                "sample_width": wav_file.getsampwidth(),
                "frames": wav_file.getnframes(),
                "language": language,
            })
        return TranscriptionOutput(
            transcript="আমার ৩ দিন ধরে চোখে ব্যথা এবং ঝাপসা লাগছে",
            detected_language=language if language in ("en", "bn") else "bn",
            language_probability=0.96,
            asr_model=f"faster-whisper-{self.model_name}",
        )


def _make_stereo_44k_wav(duration_seconds: float = 0.25) -> bytes:
    """Create a synthetic stereo 44.1 kHz WAV clip to verify real FFmpeg 16kHz mono resampling."""
    sample_rate = 44100
    num_frames = int(sample_rate * duration_seconds)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav_file:
        wav_file.setnchannels(2)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        # Mild synthetic triangle/constant non-zero tone so ffmpeg writes real audio frames.
        frames = b"".join(struct.pack("<hh", (i % 200) * 10, -(i % 200) * 10) for i in range(num_frames))
        wav_file.writeframes(frames)
    return buf.getvalue()


def test_healthz_and_ffmpeg_normalization_pipeline():
    stub = RecordingStubTranscriber()
    app = create_app(transcriber=stub)
    with TestClient(app) as client:
        health = client.get("/healthz")
        assert health.status_code == 200
        body = health.json()
        assert body["status"] == "ok"
        assert body["ffmpeg_available"] is True
        assert body["model_loaded"] is True

        wav_bytes = _make_stereo_44k_wav()
        response = client.post(
            "/transcribe",
            files={"file": ("mobile_clip.wav", wav_bytes, "audio/wav")},
            data={"language": "bn"},
        )
        assert response.status_code == 200, response.text
        data = response.json()
        assert "চোখে ব্যথা" in data["transcript"]
        assert data["detected_language"] == "bn"
        assert data["asr_model"] == "faster-whisper-stub-large-v3-turbo"
        assert data["duration_ms"] >= 0

        # Confirm FFmpeg resampled stereo 44.1 kHz down to canonical 16 kHz mono 16-bit PCM WAV.
        assert len(stub.calls) == 1
        assert stub.calls[0]["channels"] == 1
        assert stub.calls[0]["sample_rate"] == 16000
        assert stub.calls[0]["sample_width"] == 2
        assert stub.calls[0]["frames"] > 1000
        assert stub.calls[0]["language"] == "bn"


def test_transcribe_rejects_invalid_mime_empty_or_corrupt_audio():
    app = create_app(transcriber=RecordingStubTranscriber())
    with TestClient(app) as client:
        bad_mime = client.post("/transcribe", files={"file": ("note.txt", b"hello", "text/plain")})
        assert bad_mime.status_code == 415

        empty = client.post("/transcribe", files={"file": ("empty.webm", b"", "audio/webm;codecs=opus")})
        assert empty.status_code == 422

        corrupt = client.post("/transcribe", files={"file": ("bad.webm", b"not-real-audio", "audio/webm")})
        assert corrupt.status_code == 422
