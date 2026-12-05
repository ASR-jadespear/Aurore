# PC 1 Setup Guide — App Host, Database & MedGemma (`RTX 2060 Super 8 GB`)

**Role in Cluster:** Core Web/API Server + PostgreSQL + MinIO Object Storage + **MedGemma Brain** + HTTPS Gateway for Mobile Phones  
**Hardware Target:** Desktop PC with **NVIDIA RTX 2060 Super (8 GB VRAM, Turing SM 7.5)**, 16+ GB System RAM  
**Supported OS:** Ubuntu 22.04/24.04 Linux (recommended) or Windows 11 with WSL 2 (`Ubuntu`)

> **Important Note on Current `v0.1` vs `v0.2+`:**  
> The current `v0.1` codebase in `backend/aurore/main.py` enforces loopback-only access (`127.0.0.1` / `localhost` + `X-Aurore-Demo: local`). Keep `v0.1` loopback-only for local testing, and when exposing to phones/PC 2 in `v0.2+`, replace the demo guard with JWT Auth + `ALLOWED_HOSTS` (or reverse-proxy on PC 1 via Caddy/Tailscale Serve while keeping Uvicorn on `127.0.0.1:8000`).

---

## 1. Prerequisites (OS, GPU Drivers, Docker & Tailscale)

### A. NVIDIA Drivers & Container Runtime
1. Verify your NVIDIA driver supports CUDA 12+ (`>= 525.60.13` on Linux, or latest NVIDIA Game Ready/Studio driver on Windows 11 WSL 2):
   ```bash
   nvidia-smi
   ```
   Confirm it lists **`NVIDIA GeForce RTX 2060 SUPER`** with **`8192MiB`** total memory.
2. Install **Docker Engine + Docker Compose v2** (or **Docker Desktop** with WSL 2 backend on Windows).
3. *(Linux only)* Install **NVIDIA Container Toolkit** so Docker containers can use the 2060 Super:
   ```bash
   # Ubuntu/Debian quick check after installing nvidia-container-toolkit:
   sudo nvidia-ctk runtime configure --runtime=docker
   sudo systemctl restart docker
   docker run --rm --gpus all nvidia/cuda:12.3.2-base-ubuntu22.04 nvidia-smi
   ```

### B. Python, Node & Git
- **Python 3.11+** (`python3 --version`)
- **Node 22.18+** (`node -v`) — for building/running `frontend/`
- **Git**

### C. Install Tailscale (Connects PC 1 ↔ PC 2 ↔ Phones Securely)
1. Install Tailscale on PC 1 ([tailscale.com/download](https://tailscale.com/download)) and sign in with your team's Tailscale account (free Personal plan supports up to 6 users).
2. Enable Tailscale and note PC 1's **MagicDNS name** and **Tailscale IP**:
   ```bash
   tailscale up
   tailscale status
   # Example output hostname: aurore-pc1.tailnet-xxxx.ts.net (100.x.y.1)
   ```
3. Enable **HTTPS Certificates** in the Tailscale Admin Console (*DNS → Enable HTTPS Certificates* & *MagicDNS*) so phones get valid `https://...ts.net` TLS for microphone/camera permissions.

---

## 2. Download & Configure MedGemma (8 GB Turing Setup)

> **Why Ollama / `llama.cpp` instead of `vLLM` on RTX 2060 Super:**  
> RTX 2060 Super uses Turing (SM 7.5), which lacks native `bfloat16` Tensor Cores and FlashAttention-2. `Ollama` / `llama.cpp` runs **`Q4_K_M` GGUF + `FP16` compute** natively in **~4.5–5.8 GB VRAM**, leaving ~2 GB safe headroom so prescription images never trigger CUDA OOM.

### Step 2.1: Accept Google HAI-DEF Model License
1. Create/log into your Hugging Face account.
2. Open the official model page(s) (`google/medgemma-2-E4B-it` and/or `google/medgemma-1.5-4b-it`) and click **Agree and access repository** under the Health AI Developer Foundations (HAI-DEF) terms.
3. Generate a Hugging Face read token (`Settings → Access Tokens`) if pulling gated weights directly.

### Step 2.2: Option A — Install via Ollama (Fastest Setup)
1. Install Ollama on PC 1:
   ```bash
   curl -fsSL https://ollama.com/install.sh | sh
   ```
   *(On Windows, install Ollama natively or inside WSL 2.)*
2. Configure Ollama to listen for **PC 2** (over Tailscale/LAN) and cap loaded models cleanly:
   ```bash
   # Linux systemd override: sudo systemctl edit ollama
   # Add under [Service]:
   Environment="OLLAMA_HOST=0.0.0.0:11434"
   Environment="OLLAMA_MAX_LOADED_MODELS=1"
   Environment="OLLAMA_NUM_PARALLEL=1"
   Environment="OLLAMA_FLASH_ATTENTION=0"
   ```
   Restart Ollama (`sudo systemctl restart ollama`).
3. Pull the 4B multimodal MedGemma model (use `medgemma2` or a verified Hugging Face GGUF repo supporting vision `hf.co/<repo>`):
   ```bash
   # Pull MedGemma (check exact tag in Ollama library / verified HAI-DEF GGUF repo)
   ollama pull medgemma2
   # OR pull a specific Hugging Face GGUF build:
   # ollama pull hf.co/<verified-repo>/medgemma-1.5-4b-it-GGUF:Q4_K_M
   ```
4. Verify MedGemma fits in VRAM and responds via OpenAI-compatible API:
   ```bash
   curl -s http://127.0.0.1:11434/v1/chat/completions \
     -H "Content-Type: application/json" \
     -d '{
       "model": "medgemma2",
       "messages": [{"role": "user", "content": "Reply with valid JSON: {\"status\":\"ready\"}"}]
     }'
   ```
   Check `nvidia-smi` — VRAM usage should sit comfortably around **~4.5–5.8 GB / 8192 MiB**.

### Step 2.3: Option B — Direct `llama.cpp` (`llama-server`) with Multimodal `mmproj`
Use this if you want exact control over context length (`-c 8192`) and vision projector (`--mmproj`) from raw GGUF files:
1. Download both the quantized model `.gguf` (`Q4_K_M`) and its matching vision projector `mmproj-*.gguf` from a verified Hugging Face GGUF repository into `~/aurore-models/medgemma/`.
2. Launch `llama-server` on CUDA (built with `-DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=75`):
   ```bash
   ./llama-server \
     -m ~/aurore-models/medgemma/medgemma-2-e4b-it-Q4_K_M.gguf \
     --mmproj ~/aurore-models/medgemma/mmproj-medgemma-2-e4b-it-f16.gguf \
     --host 0.0.0.0 \
     --port 11434 \
     -ngl 99 \
     -c 8192 \
     --parallel 1
   ```
   This exposes the same OpenAI-compatible endpoint at `http://<PC1-TAILSCALE-IP>:11434/v1`.

> **Firewall Rule on PC 1:** Allow port `11434`, `54321`, and `9000` **only on the Tailscale interface (`tailscale0`)**—never expose them to the public internet!
> ```bash
> sudo ufw allow in on tailscale0 to any port 11434 proto tcp
> sudo ufw allow in on tailscale0 to any port 54321 proto tcp
> sudo ufw allow in on tailscale0 to any port 9000 proto tcp
> ```

---

## 3. Start Core Database, Object Storage, FastAPI & Frontend

### Step 3.1: Clone Repo & Start PostgreSQL
```bash
git clone <your-repo-url> Aurore
cd Aurore
docker compose up -d --wait postgres
```
*(In `v0.2+`, `compose.yaml` will also include `minio` on ports `9000` (S3 API) and `9001` (console) using the `core` profile. For `v0.1`, `postgres` is already configured on `127.0.0.1:54321`.)*

### Step 3.2: Backend Setup, Migrations & Seed
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt

export DATABASE_URL=postgresql+psycopg://aurore:aurore_local@127.0.0.1:54321/aurore
python -m alembic upgrade head
python -m aurore.seed
```

Create a shared backend `.env` on PC 1 (for `v0.2+` AI/OCR wiring; do not commit `.env`):
```env
DATABASE_URL=postgresql+psycopg://aurore:aurore_local@127.0.0.1:54321/aurore
MEDGEMMA_BASE_URL=http://127.0.0.1:11434/v1
MEDGEMMA_MODEL=medgemma2
ASR_BASE_URL=http://<PC2_TAILSCALE_NAME>:8001
OCR_WORKER_URL=http://<PC2_TAILSCALE_NAME>:8002
MINIO_ENDPOINT=http://127.0.0.1:9000
```

Start FastAPI:
```bash
python -m uvicorn aurore.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

### Step 3.3: Frontend Setup & Verification
In a new terminal on PC 1:
```bash
cd frontend
npm ci
npm run build
npm run preview -- --host 127.0.0.1 --port 4173 --strictPort
# Or during active UI dev:
# npm run dev -- --strictPort   (runs on 127.0.0.1:5173, proxies /api -> 127.0.0.1:8000)
```

---

## 4. Connect Mobile Phones Safely Over HTTPS (`Tailscale Serve`)

Mobile browsers **block** camera capture, microphone recording (`getUserMedia`), and PWA Service Workers on plain `http://192.168.x.x` LAN IPs. Use **Tailscale Serve** so phones hit valid `https://...ts.net` while Vite/FastAPI still see local loopback traffic:

1. Keep Vite dev (`127.0.0.1:5173`) or preview (`127.0.0.1:4173`) running—`frontend/vite.config.ts` already proxies `/api` to `http://127.0.0.1:8000`.
   *(Note: if `TrustedHostMiddleware` in `backend/aurore/main.py` rejects forwarded Tailscale `Host` headers in `v0.1`, either configure Caddy/Vite proxy to rewrite `Host: 127.0.0.1:8000` or update `ALLOWED_HOSTS` in `v0.2+` alongside replacing the loopback demo guard with auth.)*
2. Expose the frontend + `/api` proxy over HTTPS on your Tailnet:
   ```bash
   # Maps https://<pc1-name>.<tailnet>.ts.net -> http://127.0.0.1:5173
   tailscale serve --bg http://127.0.0.1:5173
   ```
3. On your Android/iOS phone:
   - Install the **Tailscale** app and sign in to the same Tailnet.
   - Open Chrome / Safari and visit `https://<pc1-name>.<tailnet>.ts.net`.
   - Test installing as a PWA (*Add to Home Screen*) and granting microphone/camera permissions.

---

## 5. PC 1 Health Check Checklist

```bash
# 1. Database + Seed working
curl -i -H 'X-Aurore-Demo: local' http://127.0.0.1:8000/api/patients/demo-alex/history

# 2. MedGemma responding + VRAM safe (< 6.5 GB / 8 GB)
curl -s http://127.0.0.1:11434/v1/models
nvidia-smi

# 3. Tailscale reachable from PC 2 & Phone
tailscale status
tailscale serve status
```

### Common Troubleshooting on PC 1
- **CUDA Out of Memory on 2060 Super:** Ensure no browser hardware-acceleration tabs, games, or second LLM instances are eating VRAM; enforce `OLLAMA_MAX_LOADED_MODELS=1` and context `-c 8192` (`<= 8K`).
- **PC 2 cannot reach port `11434` or `54321`:** Check `OLLAMA_HOST=0.0.0.0:11434` and verify UFW/Windows Firewall allows `tailscale0`. For PostgreSQL in `v0.2+`, bind `compose.yaml` Postgres to your Tailscale IP (never `0.0.0.0` without password hardening) so PC 2 workers can poll jobs.
- **Phone says "Microphone/Camera blocked":** Confirm the phone is opening `https://...ts.net`, **not** `http://192.168...` or `http://100...`.
