# PC 2 Setup Guide — GPU Voice ASR & Document OCR Worker (`RTX 4050 6 GB`)

**Role in Cluster:** Dedicated Audio Transcription (**`faster-whisper`**) + Document Layout/Table OCR (**`PaddleOCR` + `PyMuPDF` + `FFmpeg`**)  
**Hardware Target:** Laptop/PC with **NVIDIA RTX 4050 (6 GB VRAM, Ada Lovelace SM 8.9)**, 16+ GB System RAM  
**Supported OS:** Ubuntu 22.04/24.04 Linux or Windows 11 with WSL 2 (`Ubuntu`)

> **Why PC 2 does NOT host MedGemma:**  
> MedGemma 4B multimodal + vision encoder + `8192` context + display overhead exceeds 6 GB VRAM. Keeping MedGemma on PC 1 (8 GB) and offloading **Voice ASR + OCR** to PC 2's RTX 4050 keeps total VRAM on PC 2 safely at **~3.0–4.0 GB / 6 GB** with fast Ada Tensor Core throughput.

---

## 1. Prerequisites (Drivers, Docker GPU Runtime & Tailscale)

### A. NVIDIA Driver + CUDA 12 / cuDNN 9 Support
1. Verify NVIDIA driver and 6 GB VRAM on PC 2:
   ```bash
   nvidia-smi
   ```
   Confirm **`NVIDIA GeForce RTX 4050`** (~`6144MiB` / `6141MiB`) and CUDA version `>= 12.1`.
2. Install **Docker Engine + Docker Compose v2** (or **Docker Desktop** with WSL 2 GPU support on Windows).
3. Install **NVIDIA Container Toolkit** (Linux) and verify container GPU access with a CUDA 12 + cuDNN 9 base image (`faster-whisper` / `CTranslate2` requires CUDA 12 + cuDNN 9):
   ```bash
   docker run --rm --gpus all nvidia/cuda:12.3.2-cudnn9-runtime-ubuntu22.04 nvidia-smi
   ```

### B. Connect PC 2 to PC 1 via Tailscale (or Wired LAN)
1. Install Tailscale on PC 2 and log into the **same Tailnet** as PC 1:
   ```bash
   tailscale up
   tailscale ping <PC1_TAILSCALE_NAME>
   ```
2. Test that PC 2 can reach PC 1's MedGemma API:
   ```bash
   curl -s http://<PC1_TAILSCALE_NAME>:11434/v1/models
   ```
   If that times out, check PC 1's `tailscale0` firewall rule and `OLLAMA_HOST=0.0.0.0:11434`.

---

## 2. Download & Verify AI Models on PC 2 (Voice + OCR)

PC 2 runs two lightweight AI engines:
1. **`faster-whisper` (`Systran/faster-whisper-large-v3-turbo`)** — English, Bangla, and Banglish speech-to-text (`int8` = **~1.5 GB VRAM**, or `float16` = **~2.5 GB VRAM**).
2. **`PaddleOCR` (`PP-OCR` mobile `det+rec` + table layout)** — Printed lab report parsing with **`PP-FormulaNet` disabled** (**~1.0–1.5 GB VRAM** on GPU, or **0 GB VRAM** on CPU).

> **Keep PC 2 Safe Under 6 GB VRAM:**  
> Default to **`compute_type="int8"`** on `faster-whisper` (~1.5 GB VRAM) + **`max_side_limit=1200`** on mobile `PaddleOCR` (~1.0–1.5 GB VRAM), OR run `faster-whisper float16` (~2.5 GB VRAM) on GPU and `PaddleOCR` on CPU. Never enable full `PP-StructureV3` formula recognition on a 6 GB card.

### Step 2.1: Create Worker Workspace & Environment (Docker Recommended)
Create a worker folder (e.g., `~/aurore-pc2-worker` or `worker/` once Phase 2/3 code is added) using the CUDA 12 + cuDNN 9 runtime base:

```dockerfile
# Dockerfile.pc2-worker
FROM nvidia/cuda:12.3.2-cudnn9-runtime-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-pip python3-venv ffmpeg libgl1 libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN python3 -m pip install --no-cache-dir --upgrade pip && \
    python3 -m pip install --no-cache-dir \
      fastapi uvicorn[standard] httpx pydantic \
      faster-whisper pymupdf pdfplumber rapidfuzz \
      paddlepaddle-gpu==2.6.2 paddleocr
# Note: If paddlepaddle-gpu CUDA version conflicts with cuDNN 9 on your host,
# install CPU `paddlepaddle` instead (`0 GB VRAM`) while keeping `faster-whisper` on CUDA!
```

*(Tip: Using CPU `paddlepaddle` + GPU `faster-whisper` avoids CUDA/cuDNN version clashes between Paddle and CTranslate2 inside one container—or run Whisper and PaddleOCR in two separate lightweight containers!)*

### Step 2.2: Pre-Download Models (So First Request Has Zero Cold Delay)
Run a one-time download script to cache weights into a persistent Docker volume (`~/.cache/huggingface` and `~/.paddleocr`):

```bash
# Pre-download faster-whisper large-v3-turbo (CTranslate2 weights, ~800MB-1.6GB)
python3 -c "
from faster_whisper import WhisperModel
model = WhisperModel('large-v3-turbo', device='cuda', compute_type='int8')
print('Whisper large-v3-turbo CUDA ready!')
"

# Pre-download PaddleOCR mobile detection & recognition models (English + layout)
python3 -c "
from paddleocr import PaddleOCR
ocr = PaddleOCR(use_angle_cls=True, lang='en', use_gpu=False, show_log=False)
print('PaddleOCR ready!')
"
```

Verify CUDA recognition in `CTranslate2`:
```bash
python3 -c "import ctranslate2; print('CUDA GPUs:', ctranslate2.get_cuda_device_count())"
# Expect: CUDA GPUs: 1
```

---

## 3. Configure & Start PC 2 Worker Services

Create `.env` on PC 2 pointing back to **PC 1** over Tailscale (never commit secrets):

```env
# PC 1 Endpoints (via Tailscale MagicDNS)
MEDGEMMA_BASE_URL=http://<PC1_TAILSCALE_NAME>:11434/v1
MEDGEMMA_MODEL=medgemma2
DATABASE_URL=postgresql+psycopg://aurore:aurore_local@<PC1_TAILSCALE_NAME>:54321/aurore
MINIO_ENDPOINT=http://<PC1_TAILSCALE_NAME>:9000

# PC 2 Local Inference Tuning (RTX 4050 6GB safe defaults)
ASR_MODEL_NAME=large-v3-turbo
ASR_DEVICE=cuda
ASR_COMPUTE_TYPE=int8
OCR_USE_GPU=false
OCR_MAX_SIDE_LIMIT=1200
```

Expose the two worker microservices on PC 2's Tailscale interface:
- **Port `8001` — ASR Service (`POST /transcribe`):**
  1. Accepts `.webm` (Android/iOS 18.4+) or `.m4a` (legacy iOS Safari) audio uploaded from FastAPI/phone.
  2. Normalizes via `ffmpeg -i input -ar 16000 -ac 1 -c:a pcm_s16le out.wav`.
  3. Transcribes with `faster-whisper large-v3-turbo` (`initial_prompt` seeded with common medical & Bangla terms) and returns the transcript + detected language (`en`/`bn`) for user verification.
- **Port `8002` — Document OCR & Routing Service (`POST /extract`):**
  1. Downloads document securely via PC 1's short-lived MinIO presigned GET URL.
  2. **Tier A:** Checks if PDF has selectable text via `PyMuPDF` (`fitz`) + `pdfplumber` (~50 ms, no AI).
  3. **Tier B:** If printed lab table photo/scan → runs `PaddleOCR` (`max_side_limit=1200`, no formula model) → sends extracted Markdown text to **PC 1's `MEDGEMMA_BASE_URL`** for JSON structuring.
  4. **Tier C:** If handwritten / mixed EN-BN prescription → sends compressed image directly to **PC 1's `MEDGEMMA_BASE_URL`** multimodal vision API → normalizes drugs with `rapidfuzz` / `pg_trgm` → saves **`pending_confirmation`** draft to PostgreSQL.

Allow PC 1 to reach ports `8001` and `8002` **only on Tailscale (`tailscale0`)**:
```bash
sudo ufw allow in on tailscale0 to any port 8001 proto tcp
sudo ufw allow in on tailscale0 to any port 8002 proto tcp
```

---

## 4. Connect PC 2 to the Main App on PC 1

1. On **PC 1**, confirm `.env` points to PC 2:
   ```env
   ASR_BASE_URL=http://<PC2_TAILSCALE_NAME>:8001
   OCR_WORKER_URL=http://<PC2_TAILSCALE_NAME>:8002
   ```
2. Restart FastAPI on **PC 1** so it picks up PC 2's endpoints.
3. Verify connectivity from **PC 1 → PC 2**:
   ```bash
   # Run from PC 1 terminal:
   curl -s http://<PC2_TAILSCALE_NAME>:8001/healthz
   curl -s http://<PC2_TAILSCALE_NAME>:8002/healthz
   ```

---

## 5. End-to-End Verification Checklist (Both PCs + Phone)

1. **PC 2 VRAM Check:** Run `nvidia-smi` on PC 2 during voice transcription—peak VRAM should stay around **~1.5–2.8 GB / 6144 MiB**.
2. **Voice End-to-End Test (Phone → PC 1 → PC 2 → PC 1):**
   - On phone (`https://<PC1_TAILSCALE_NAME>.ts.net`), record a 5-second Bangla/English symptom clip.
   - Verify transcript returns for user confirmation, then confirms → routes via PC 1 MedGemma → maps strictly to a `care_category` and verified doctor list.
3. **OCR End-to-End Test (Phone → MinIO on PC 1 → PC 2 → MedGemma on PC 1):**
   - Upload a synthetic digital lab PDF (should hit Tier A `PyMuPDF` in `< 200 ms`), a printed lab photo (Tier B `PaddleOCR` + MedGemma), and a synthetic handwritten Rx photo (Tier C MedGemma VLM).
   - Confirm results land in **`pending_confirmation`** and do **not** create `medication_schedule` rows until the user explicitly taps **Confirm**.
4. **Offline / Resilience Check:**
   - Stop PC 2 temporarily. Verify PC 1 still handles deterministic `v0.1` questionnaire intake, doctor discovery, and digital PDF extraction without crashing.

### Common Troubleshooting on PC 2
- **`libcudnn_ops.so.9` or `cublas64_12` not found in `faster-whisper`:** Ensure the Docker image uses `nvidia/cuda:12.x-cudnn9-runtime-ubuntu22.04` (cuDNN **9**, not 8), or install `nvidia-cudnn-cu12` / `nvidia-cublas-cu12` inside the venv and export `LD_LIBRARY_PATH`.
- **CUDA OOM on RTX 4050 (6 GB):** Switch `ASR_COMPUTE_TYPE=int8` (~1.5 GB) and set `OCR_USE_GPU=false` so `PaddleOCR` runs in system RAM while Whisper owns the GPU cleanly.
- **High latency between PC 1 and PC 2:** Confirm both PCs have a **direct** Tailscale peer connection (`tailscale status` should show `direct`, not `relay`), or plug both into the same wired/5GHz router.
