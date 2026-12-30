# Aurore Voice ASR Worker (PC 2 Microservice)

Standalone speech-to-text service for Feature 1 (English, বাংলা, and Banglish symptom capture).

## Endpoints

- `GET /healthz` — reports model name, device, compute type, FFmpeg availability, and model load status.
- `POST /transcribe` — accepts `multipart/form-data` with `file` (`.webm`, `.m4a`, `.mp4`, `.ogg`, `.wav`, `.mp3`, max 10 MB) and optional `language` (`en`, `bn`, or `auto`). Normalizes input to `16 kHz` mono PCM WAV using `ffmpeg` and transcribes via `faster-whisper` (`vad_filter=True` + bilingual medical `initial_prompt`).

## Run on PC 2 (NVIDIA RTX 4050 6 GB · CUDA 12 + cuDNN 9)

```bash
docker build -t aurore-asr-gpu -f worker/asr/Dockerfile worker/asr
docker run --rm --gpus all -p 8001:8001 \
  -v aurore-hf-cache:/cache/huggingface \
  -e ASR_MODEL_NAME=large-v3-turbo \
  -e ASR_DEVICE=cuda \
  -e ASR_COMPUTE_TYPE=int8 \
  aurore-asr-gpu
```

## Run on CPU (No NVIDIA GPU)

```bash
docker build -t aurore-asr-cpu -f worker/asr/Dockerfile.cpu worker/asr
docker run --rm -p 8001:8001 \
  -v aurore-hf-cache:/cache/huggingface \
  -e ASR_MODEL_NAME=small \
  -e ASR_DEVICE=cpu \
  -e ASR_COMPUTE_TYPE=int8 \
  aurore-asr-cpu
```

Then point PC 1's backend `.env` to:

```env
ASR_BASE_URL=http://<PC2_TAILSCALE_NAME>:8001
```
