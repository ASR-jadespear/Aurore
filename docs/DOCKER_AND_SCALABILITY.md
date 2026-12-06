# Docker Strategy, Lightweight Footprint & Scalability Blueprint

## 1. Should We Use Docker?

**Yes — definitively, with strict container separation and Docker Compose Profiles.**

Project Aurore already uses Docker Compose (`compose.yaml`) for PostgreSQL 17. Expanding that into a clean, multi-service containerized architecture solves four critical problems at once:
1. **Reproducibility across all 5 team machines & dual-professor grading:** Guarantees identical PostgreSQL 17/18 extensions (`pg_trgm`, `btree_gist`), Python/FFmpeg/Poppler binaries, and Node build outputs (`DB-18`, PDF §12 Step 01).
2. **Dependency Isolation (Keeping the Core Lightweight):** Heavy AI/OCR libraries (PyTorch, CTranslate2, PaddlePaddle, CUDA runtimes) NEVER pollute the core FastAPI API image.
3. **Production Parity:** The exact same images run locally via `docker compose`, on a single cloud VM, or on managed container platforms (Kubernetes / ECS / Cloud Run).
4. **Clean GPU Pass-Through:** Docker + NVIDIA Container Toolkit cleanly isolates `vLLM` / `faster-whisper` GPU containers from web services.

### What NOT to Do
- **Do NOT put FastAPI, React, PaddleOCR, Whisper, and MedGemma into one monolithic Dockerfile.** That creates an 8–15 GB image that crashes small servers, slows CI/CD builds to 20+ minutes, and forces you to scale GPU containers just to serve JSON API traffic.

---

## 2. Industry-Standard Container Topology (Compose Profiles)

Organize `compose.yaml` using **profiles** so anyone can boot the minimal stack on an 8 GB laptop OR the full AI+GPU stack on a workstation/server:

| Service | Container Image / Base | Profile | Idle RAM Target | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **`postgres`** | `postgres:17` (`pg_trgm` enabled) | default | ~150–250 MB | 3NF source of truth, RLS, procedures, triggers, `symptom_lexicon`, `SKIP LOCKED` job queue. |
| **`migrate`** | `backend/Dockerfile` (`alembic upgrade head && python -m aurore.seed`) | `full` | Exits after run | Idempotent DB migration & seed before `api` starts (`service_completed_successfully`). |
| **`api`** | Multi-stage `backend/Dockerfile` (`python:3.12-slim`, non-root `appuser`) | `full` | ~120–180 MB | Auth, deterministic intake, `pg_trgm` safety gate, batched doctor discovery, atomic booking. |
| **`edge`** | Multi-stage `frontend/Dockerfile` (`node:22-alpine` build + `caddy:2-alpine`) | `full` | ~25 MB | Brotli/Zstd/Gzip static PWA serving, `/api/*` + `/healthz` + `/readyz` reverse proxy. |
| **`asr-cpu` / `asr-gpu`** | `worker/asr/Dockerfile.cpu` or `Dockerfile` (`faster-whisper` + `ffmpeg`) | `asr-cpu` / `asr-gpu` | ~1.5–2.5 GB | Isolated speech-to-text HTTP worker (`POST /transcribe`, 16 kHz mono WAV normalization). |
| **`minio`** *(Phase 3)* | `minio/minio` + bucket init | `storage` | ~120 MB | S3-compatible object storage for prescription photos & lab PDFs. |
| **`worker-doc`** *(Phase 3)* | `python:3.12-slim` + `PyMuPDF`, `httpx` (+ optional `PaddleOCR`) | `ai-cpu` / `full` | ~300–500 MB | Tier A digital PDF extraction + Tier B/C MedGemma VLM caller (no local LLM weights). |
| **`medgemma`** | `vllm/vllm-openai` (Prod GPU) OR `ollama/ollama` (Local Dev) | `ai-gpu` / `ai-local` | ~4.5 GB (E4B) – ~18 GB (26B Q4) | Isolated OpenAI-compatible inference server (`--gpus all`). |

### Total Footprint by Mode
- **Mode 1 — Core + Cloud/External AI Adapter (Ultra-Lightweight VPS / Laptop):**
  - Runs `edge` + `api` + `postgres` (plus `minio` in Phase 3): **~350–550 MB total RAM**, runs smoothly on a $5–$12/month 2 vCPU / 2 GB RAM cloud server or any team laptop.
- **Mode 2 — Self-Hosted Local Dev (No Dedicated Server GPU):**
  - `full` + `asr-cpu` + local `Ollama` (`medgemma-1.5-4b-it` or `medgemma-2-E4B-it` quantized): fits on a **16 GB RAM developer machine**.
- **Mode 3 — Full Self-Hosted Clinical/Academic Server (GPU):**
  - `full` + `asr-gpu` + `worker-doc` + `vLLM` (`medgemma-2-26B-MoE-it` AWQ/Q4 or `medgemma-2-E4B-it`) on a **24 GB VRAM GPU** (RTX 3090/4090/A10G/L4).

---

## 3. Multi-Stage Dockerfile Standards

Apply these non-negotiable standards across every Dockerfile:

1. **Multi-Stage Builds:** Compile wheels / build Vite bundles in a `builder` stage; copy only artifacts into minimal runtime stages.
2. **Non-Root Runtime User:** Create dedicated `appuser` (`UID 10001`) in every custom image; never run FastAPI or workers as `root`.
3. **Aggressive `.dockerignore`:** Exclude `.git`, `node_modules`, `.venv`, `__pycache__`, `*.pdf`, test artifacts, and local model checkpoints.
4. **Explicit Healthchecks & Graceful Shutdown:**
   - Every service implements `/healthz` (liveness) and `/readyz` (verifies PostgreSQL connectivity).
   - Uvicorn handles `SIGTERM` cleanly so in-flight bookings or OCR jobs finish before container cycling.
5. **Immutable Config & Secrets:**
   - Zero hardcoded passwords in production compose files (keep `aurore_local` strictly in `.env.example` / local dev overrides). Inject `DATABASE_URL`, `JWT_SECRET`, `MINIO_ACCESS_KEY`, and `MEDGEMMA_API_KEY` via `.env` / Docker secrets.

---

## 4. How to Keep the App Both Lightweight AND Scalable

| Bottleneck | Why Naive Apps Break | Aurore Engineering Solution |
| :--- | :--- | :--- |
| **8 MB Phone Photos** | Slow 4G upload; exhausts FastAPI RAM & proxy buffers. | **Client-side Canvas resize + WebP/JPEG compression (< 400 KB)** + **Direct Presigned PUT to MinIO/S3** (0 bytes pass through FastAPI). |
| **Long AI/OCR Requests (3–15s)** | Blocks ASGI event loop; mobile requests time out at 30s. | **Threadpool/async non-blocking adapters** for interactive triage + **PostgreSQL `FOR UPDATE SKIP LOCKED` job queue** (no Redis required) + **SSE progress stream** (`/api/jobs/{id}/events`) for OCR. |
| **Database Connection Exhaustion** | 20 FastAPI/worker replicas open 500 idle Postgres connections. | **SQLAlchemy pool sizing + PgBouncer** in transaction pooling mode in production (note: set `SET LOCAL` per transaction for RLS compatibility). |
| **Voice Audio Bloat** | Uncompressed WAV recordings eat mobile data & trigger Whisper hallucinations on silence. | **Browser `MediaRecorder` Opus/AAC at ~48 kbps (~200 KB / 30s)** + Web Audio level detection + server FFmpeg `16 kHz` WAV normalization. |
| **Expensive GPU Calls on Clean PDFs** | Sending crisp digital diagnostic PDFs to a VLM wastes GPU cycles. | **Lean Tiered Router:** `PyMuPDF` parses digital PDFs in ~50 ms on CPU; **MedGemma VLM** (with optional `PaddleOCR` pre-pass) handles scanned lab grids and handwritten Rx, normalized via `pg_trgm`. |
| **N+1 Slot & Directory Queries** | Fetching `/doctors/{id}/slots` per doctor creates 12+ round trips on mobile 4G. | **Single-query batched `slots` in `GET /api/doctors`** + HTTP `ETag`/`Cache-Control` + indexed PostgreSQL partial/composite indexes (`DB-08`). |
| **Bundle Bloat on Mobile Browsers** | Shipping charts, camera cropper, and heavy WASM on first load hurts 3G/4G TTI. | **Zero-dependency PWA (`manifest.webmanifest` + `sw.js` shell cache)** + route-based `React.lazy()` code splitting; initial bundle `< 165 KB` gzipped. |

---

## 5. Production Observability & Reliability Checklist

- **Structured JSON Logging:** Log `request_id`, `job_id`, `user_role`, `route`, `latency_ms`, and `pipeline_tier` — **never log raw clinical text, prescriptions, or PII**.
- **Metrics (`/metrics`):** Track HTTP p95 latency, DB pool saturation, queue depth, OCR job latency by tier (`pymupdf` vs `paddleocr` vs `medgemma`), ASR fallback rate, and MedGemma schema-validation retry rate.
- **Rate Limiting & Abuse Protection:** Per-user & per-IP rate limits at the edge proxy and API (e.g., max 10 OCR uploads/min, max 15 voice transcriptions/min, max 10 MB file upload ceiling enforced at presigned S3 policy!).
- **Circuit Breaker on AI Tier:** If MedGemma or ASR fails 3 consecutive requests or exceeds timeout (`15s`), trip a 60s circuit breaker and immediately switch intake to the deterministic PostgreSQL rule graph with a clear banner: *"AI assistant temporarily unavailable — continuing with guided questions."*

---

## 6. Two-PC Local Cluster Plan (`RTX 2060 Super 8 GB` + `RTX 4050 6 GB`)

With **PC 1 (`RTX 2060 Super 8 GB`, Turing SM 7.5)** and **PC 2 (`RTX 4050 6 GB`, Ada Lovelace SM 8.9)**, assign **MedGemma** to the **8 GB** card (since 4B multimodal + 8K KV cache + OS headroom exceeds 6 GB) and assign **Voice ASR + Document OCR** to the **6 GB RTX 4050**:

```text
  [Phones on Tailscale HTTPS / LAN]
                 │
                 ▼ HTTPS (Caddy + Tailscale cert)
  ┌──────────────────────────────────────────────────────┐
  │ PC 1: RTX 2060 Super (8 GB VRAM) — App + MedGemma    │
  │ - Core Stack: Caddy + React PWA + FastAPI + Postgres │
  │   + MinIO (~500–600 MB RAM)                          │
  │ - GPU VRAM (~4.5–5.8 GB): MedGemma 2 E4B / 1.5 4B    │
  │   (Q4_K_M via Ollama or llama-server)                │
  └──────────────┬───────────────────────────────────────┘
                 │ Private Mesh (Tailscale / Gigabit LAN)
                 ▼
  ┌──────────────────────────────────────────────────────┐
  │ PC 2: RTX 4050 (6 GB VRAM) — Voice ASR + OCR Worker  │
  │ - GPU VRAM (~1.5–2.5 GB): faster-whisper             │
  │   large-v3-turbo (int8 ~1.5 GB or float16 ~2.5 GB)   │
  │ - GPU/CPU (~1–1.5 GB): Mobile PaddleOCR (det+rec,    │
  │   max_side_limit=1200, formula OFF) + PyMuPDF/FFmpeg │
  │ - Calls PC 1's MedGemma HTTP endpoint for final JSON │
  └──────────────────────────────────────────────────────┘
```

### Why This Split Fits Both Cards Safely
1. **PC 1 (`8 GB`) keeps MedGemma out of OOM:** `MedGemma 2 E4B` / `1.5 4B` (`Q4_K_M` + vision encoder + `8192` KV cache) uses ~4.5–5.8 GB VRAM; trying to squeeze it onto the 6 GB card leaves almost zero buffer for OS/display and image activations.
2. **PC 2 (`6 GB` RTX 4050) stays comfortably under ~4.0 GB VRAM:** Running `faster-whisper large-v3-turbo` (`int8` ~1.5 GB, or `float16` ~2.5 GB) alongside lightweight mobile `PaddleOCR det+rec` (`max_side_limit=1200`, `PP-FormulaNet` OFF — or `PaddleOCR` on CPU) leaves ~2 GB safety headroom on the 6 GB card.
3. **Mobile HTTPS Requirement:** Mobile browsers block `getUserMedia` (mic/camera) and PWA installation on plain `http://192.168.x.x`. Use **Tailscale (`tailscale serve` / `tailscale cert`) + Caddy** on PC 1 so team phones access Aurore over a valid `https://...ts.net` URL automatically.
4. **Resilient Fallback:** If PC 2 goes offline during development, PC 1 still runs `PyMuPDF` digital PDF parsing and `v0.1`'s deterministic questionnaire—and can optionally fall back to CPU Whisper on PC 1.
