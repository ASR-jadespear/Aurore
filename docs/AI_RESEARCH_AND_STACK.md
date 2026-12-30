# AI, Voice & OCR Research — Stack Selection & Benchmarks

This document captures the technical research and architectural trade-offs for Aurore's two flagship AI capabilities:
1. **MedGemma Symptom Recognition + Voice Care Navigation (EN / BN / Banglish)**
2. **Prescription & Medical Lab Test OCR, Classification, and Health Tracking**

---

## 1. MedGemma Model Selection & Serving Strategy

Google's **MedGemma** family (released under the **Health AI Developer Foundations / HAI-DEF** license) offers open-weight medical text and multimodal models:

| Model Variant | Base Architecture | Active / Total Params | Context Window | Key Strengths & Trade-offs | Best Role in Aurore |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`google/medgemma-2-E4B-it`** | Gemma 4 | 4B effective dense | 128K | Multimodal (vision + text + **native audio**). Quantized INT4/INT8 builds run in ~4–5 GB RAM/VRAM. Lower accuracy on complex Bengali cursive OCR than larger models. | **Recommended dev & single-GPU / lightweight edge model** for symptom extraction, JSON navigation, and structured parsing. |
| **`google/medgemma-1.5-4b-it`** | Gemma 3 | 4B dense | 128K | Mature ecosystem support across Ollama, llama.cpp, and vLLM; strong medical image & text baseline (~3–5 GB VRAM quantized). | **Battle-tested 4B fallback** if vLLM/Ollama environment uses Gemma 3 runners. |
| **`google/medgemma-2-26B-MoE-it`** (`26B-A4B`) | Gemma 4 MoE | ~4B active / 26B total | Up to 256K (128K validated) | High reasoning & multilingual (Bangla/English) accuracy, native medical tool calling & grounding. Needs ~16–18 GB VRAM quantized (Q4/AWQ) or ~54 GB BF16. | **Recommended production server model** on an L4/A10G/RTX 4090/A100 GPU or managed Vertex AI endpoint. |

### Critical Technical Findings for MedGemma
1. **Quantization & Structured JSON Stability:**
   - Symptom navigation and OCR normalization require **strict schema-constrained JSON** (matching PostgreSQL `care_category` IDs, `symptom` IDs, dosages, and numeric lab values).
   - Aggressive 2-bit/3-bit quantization degrades JSON syntax and non-Latin script fidelity. Use **BF16/FP16** or **AWQ / Q4_K_M / Q8_0** with **guided/structured decoding** (`vLLM` guided JSON / `Outlines` / Pydantic retry validation).
2. **Bengali (বাংলা) & Mixed Banglish Handling:**
   - Base Gemma 4 / MedGemma 2 models handle English and translated Bangla well, while 4B edge variants can struggle on raw Bengali handwritten OCR or show cross-script noise if unguided.
   - **Solution:** Keep all system prompts, JSON keys, and enum IDs in **English**; instruct MedGemma to accept English, Bangla, or Banglish input and emit bilingual `summary_en` + `summary_bn` fields backed by curated `care_category` labels from PostgreSQL (`display_name_en`, `display_name_bn`).
3. **Serving Abstraction (`InferenceAdapter`):**
   - Never couple FastAPI or workers directly to Ollama or Hugging Face `transformers` inside the API process.
   - Define a minimal Python `LLMClient` interface speaking the **OpenAI-compatible `/v1/chat/completions` + structured JSON schema** protocol.
   - That single interface swaps seamlessly between:
     - **Local Laptop / Dev:** Ollama (`medgemma` / `medgemma-1.5-4b-it`) or `llama.cpp` server (`--profile ai-local`)
     - **Production Single/Multi-GPU:** **vLLM** (`--profile ai-gpu`, PagedAttention + continuous batching + guided JSON)
     - **Managed Serverless / No-GPU VPS:** Vertex AI Model Garden / Hugging Face Inference Endpoint / Gemini API adapter

### Non-Diagnostic Safety Contract
Per `Project_Aurore_Design_Report.pdf` (§2.3, §5.1) and HAI-DEF terms, MedGemma is **never** deployed for autonomous diagnosis:
```python
class SymptomNavigationOutput(BaseModel):
    detected_symptoms: list[str]              # Mapped to curated symptom IDs where possible
    urgency_flag: Literal["routine", "prompt", "urgent_escalation"]
    red_flags_detected: list[str]
    follow_up_questions: list[ClarifyingQuestion]  # 0 to 3 focused questions
    candidate_care_category_id: str | None    # Must exist in PostgreSQL `care_category`
    confidence: Literal["high", "medium", "low"]
    explanation_en: str
    explanation_bn: str
```
- A **deterministic red-flag rule engine** executes *before* MedGemma (short-circuiting emergencies immediately) and *after* MedGemma (verifying `candidate_care_category_id` against `care_category`, escalating `low` confidence or unrecognized categories to General Medicine / Professional Assessment, and ranking doctors solely through `fn_doctor_match_score`).

---

## 2. Voice Feature Research (Mobile + English/Bangla)

### Why Browser `Web Speech API` Alone Is Not Industry Standard
- `webkitSpeechRecognition` is inconsistent or unsupported inside iOS Safari PWAs and Firefox, breaks silently under poor mobile bandwidth, sends raw patient voice to third-party browser vendor clouds without data residency control, and performs poorly on **Bangla-English code-switching** ("amar 3 din dhore fever ar matha betha").

### Recommended Voice Architecture

| Layer | Chosen Technology | Why It Wins for Mobile & Lightweight Scale |
| :--- | :--- | :--- |
| **1. Client Audio Capture** | Browser `MediaRecorder` with runtime MIME probing | Checks `MediaRecorder.isTypeSupported()`: uses `audio/webm;codecs=opus` on Android Chrome & iOS 18.4+, falls back to `audio/mp4` (AAC) on older iOS Safari. Bitrate capped (~48–64 kbps) so 30s of voice is only **~200 KB**. |
| **2. Client Silence Trimming** | **Silero VAD** (`@ricky0123/vad-web` via ONNX Runtime Web, ~2 MB lazy-loaded) | Runs inside the phone browser: trims dead air and stops background fan/traffic noise from triggering ASR hallucinations or wasting mobile data. |
| **3. Server Audio Normalization** | `FFmpeg` in worker | Transcodes `.webm` / `.m4a` to canonical `16 kHz` mono PCM WAV before inference. |
| **4. Primary Multilingual ASR** | **`faster-whisper` (`whisper-large-v3-turbo`, INT8)** | Shrunk 4-layer decoder runs ~5x faster than `large-v3` while retaining strong **Bangla, English, and Banglish** code-switching accuracy. With `compute_type="int8"`, fits comfortably in ~2–3 GB RAM/VRAM. Use `initial_prompt` seeded with common medical/Bangla terms (`"জ্বর, মাথা ব্যথা, কাশি, fever, tablet, mg, prescription"`). |
| **5. Clinical Audio Alternative** | **Google `MedASR` (105M Conformer)** or **MedGemma 2 E4B native audio** | `MedASR` (~105M params, trained on ~5,000 hrs medical speech) excels at English clinical vocabulary and drug dictations (e.g., doctor-side note dictation). `MedGemma 2 E4B` processes audio natively for all-in-one edge deployments. Route English clinical dictation → `MedASR`, patient EN/BN/Banglish → `faster-whisper large-v3-turbo`. |
| **6. Voice Output / Accessibility** | Pre-recorded Bangla/EN audio prompts + optional Piper TTS / browser `speechSynthesis` | Lightweight spoken medication reminders (`SW-11` / PDF §10) without heavy neural TTS GPU overhead. |

### UX Rule: Always Verify Before Submitting
- The mobile UI displays the transcribed text in an editable card (`"Did you mean: ..."` with microphone re-record button) so ASR typos on drug names or Bengali words are corrected by the patient before calling MedGemma or saving records.

---

## 3. OCR & Document Classification Research (Prescriptions & Medical Tests)

### Why Single-Engine OCR Fails on Medical Documents
1. **Tesseract v5:** Lightweight on CPU, acceptable only on flat printed English scans; **fails severely** on cursive doctor handwriting, broken Bengali *matras* / compound characters (*juktakkhor*), skewed phone photos, and multi-column lab grids.
2. **Pure PaddleOCR (PP-OCRv5/v6):** Excellent layout/table detection (`PP-Structure`) and strong printed English/tabular lab reports on modest CPU/GPU, but out-of-the-box CNN/RNN lines degrade on messy handwritten Bengali/English prescriptions unless fine-tuned.
3. **Pure Large Multimodal VLM for Everything:** High accuracy on messy handwriting and Bangla-English context ("Tab. Napa 500mg — ১+০+১ খাওয়ার পর"), **but** running a multimodal VLM on every clean digital PDF wastes 5–15 seconds of GPU compute per page.

### Recommended Solution: 3-Tier Adaptive Document Pipeline

```text
Uploaded Document (PDF or Phone Image)
   │
   ├──► [Check 1] Is it a Digital PDF with embedded selectable text?
   │       └─ YES ──► TIER A: PyMuPDF (`fitz`) + `pdfplumber`
   │                  - Latency: ~50 ms, 0 GPU, 100% crisp text & table coordinates
   │                  - Covers lab portals (Popular / Ibn Sina / Square / Labaid PDFs)
   │
   ├──► [Check 2] Image / Scanned PDF ──► Lightweight Document Classifier + Layout Check
   │       (Fast pre-pass: PaddleOCR PP-Structure / PP-OCRv5-v6 OR compact classifier)
   │       │
   │       ├─► Printed Lab Report / Diagnostic Table:
   │       │      └─► TIER B: PaddleOCR (PP-OCR + PP-Structure Table Parser)
   │       │          Extracts Markdown/HTML tables ─► MedGemma Text structures into
   │       │          strict `LabObservation[]` JSON (test_name, value, unit, ref_range).
   │       │
   │       └─► Handwritten / Mixed Printed+Handwritten Prescription:
   │              └─► TIER C: Multimodal VLM (`MedGemma 1.5 4B` / `MedGemma 2 E4B`
   │                  or `26B-MoE` / cloud VLM fallback)
   │                  Reads holistic visual layout + medical drug priors ─► outputs
   │                  strict `PrescriptionExtraction` JSON with per-field confidence.
```

### Key Accuracy & Safety Enhancements for Bangladeshi Prescriptions & Labs
1. **Local Drug & Lab Normalization Dictionary:**
   - Store a curated reference table of common generics, local brand names (e.g., *Napa / Paracetamol*, *Seclo / Omeprazole*, *Azith / Azithromycin*), dose units (`mg`, `ml`, `IU`, `tablet`, `drops`), and standard lab biomarkers (`HbA1c`, `CBC`, `Hemoglobin`, `Creatinine`, `ALT/SGPT`, `TSH`, `Lipid Profile`) with canonical units.
   - Fuzzy-match (`pg_trgm` / RapidFuzz) OCR-extracted medicine and test names against this catalog and surface matched vs unmatched warnings cleanly in the review UI.
2. **Bengali Frequency Pattern Parser:**
   - Deterministic post-processor recognizes standard local Rx notations (`1+0+1`, `১+০+১`, `OD/BD/TDS/QID`, `খাবার আগে/পরে`, `দিন`) to propose structured `recurrence_code` + timing slots—still editable by the user before confirmation.
3. **Client-Side Phone Photo Hygiene:**
   - Guide phone users with an on-screen prescription frame overlay, auto-rotate via EXIF metadata, optionally apply mild adaptive contrast/sharpening, and warn immediately on the client if image resolution is too blurry/low (`< 800px` wide) before wasting an upload.
4. **Mandatory Confirmation Gate (Non-Negotiable):**
   - Every parsed prescription or lab report enters PostgreSQL with `extraction_status = 'pending_confirmation'`.
   - The mobile review UI shows the **cropped source image alongside editable fields**, highlights low-confidence fields, and requires explicit user confirmation (`Confirm & Save`) before `pr_confirm_prescription` activates any medication schedule or inserts `health_observation` time-series points.

---

## 4. Running Without a Local GPU (Free Cloud & Laptop CPU Options)

When team members do not have a dedicated GPU on their laptops, **avoid using Kaggle Notebooks or Google Colab free tier + tunnels (`ngrok` / `cloudflared`) as an always-on API backend**:
- Both Colab and Kaggle Terms of Service prohibit running persistent headless web servers on free interactive notebooks.
- Free sessions drop due to idle timeouts / session caps (re-downloading multi-GB weights each time), and free `ngrok` URLs change on every restart.
- Keep Kaggle/Colab strictly for **offline notebook experiments, prompt tuning, or accuracy evaluation** on synthetic fixtures.

### Recommended Zero-Compromise Setup Without a Laptop GPU

| Option | Cost / Free Quota | Model You Can Run | Best Use Case |
| :--- | :--- | :--- | :--- |
| **1. Modal (Serverless GPU API)** *(Recommended)* | **$30/month free credits** (Starter tier, per-second billing, scales to zero when idle) | Real **`MedGemma 2 E4B`** or **`MedGemma 2 26B-MoE`** + `faster-whisper` via **vLLM** OpenAI-compatible API | **Live mobile demo, team integration & defense.** Costs $0 while idle; $30/mo comfortably handles hundreds of test/demo calls on real cloud GPUs (T4/L4/A10G). |
| **2. Lightning AI Studios** | **~15–30 free credits/month** (~22–50 GPU hrs) + `.edu` academic tier perks | Real **`MedGemma 2`** / **`faster-whisper`** inside an interactive cloud workspace | Interactive sprint debugging, fine-tuning/prompt testing, and live instructor walkthroughs. |
| **3. Local Laptop CPU (`GGUF` via `llama.cpp` / `Ollama`)** | **$0, 100% offline** | **`medgemma-2-E4B-it`** / **`medgemma-1.5-4b-it`** (`Q4_K_M`, ~3.5–4.5 GB RAM + ~1–2 GB vision buffer) | Offline development on laptops with 8–16 GB RAM (~15–50 tok/s on modern DDR5/Apple Silicon; ~4–10 tok/s on older DDR4 CPUs). |
| **4. Google Cloud Free Trial (Vertex AI)** | **$300 trial credits** (new GCP accounts) | **`MedGemma 2`** via Vertex AI Model Garden / L4 VM | Dedicated high-throughput staging or final-week stress benchmarks. |
| **5. Google AI Studio (Gemini Free Tier)** | **Free rate-limited API** | Gemini Flash/Pro *(not MedGemma weights directly)* | Rapid UI/schema prototyping via the same `InferenceAdapter` before switching `.env` `LLM_BASE_URL` to Modal's MedGemma endpoint. |

### Practical Team Workflow (Best of Both Worlds)
1. **Everyday coding on laptop (`$0`, no GPU):** Run `docker compose` `core` profile + `v0.1` deterministic fallback (or `Ollama` CPU `Q4_K_M` 4B when testing text prompts locally).
2. **Real MedGemma + Whisper + Prescription VLM testing & phone demo:** Point `.env` `MEDGEMMA_BASE_URL` and `ASR_BASE_URL` to your **Modal** serverless endpoint—so your phone app hits **real MedGemma** on a cloud GPU with zero laptop heat and $0 idle cost.

---

## 5. Local Self-Hosted GPU VRAM Sizing Guide

If you choose to self-host **all AI models locally** on your own hardware, exact VRAM depends on quantization, KV-cache context size, and whether OCR runs on CPU or GPU:

| Component | Quantized / Lightweight VRAM | Unquantized / Full Server VRAM | Optimization Note |
| :--- | :--- | :--- | :--- |
| **`MedGemma 2 E4B` / `1.5 4B`** *(with vision + 8K–16K KV cache)* | **~4.5–6.5 GB** (`Q4_K_M` / `INT4`) | **~10–12 GB** (`BF16`/`FP16`) | Add ~1–2 GB headroom for vision encoder activations when passing prescription photos. |
| **`MedGemma 2 26B-MoE`** *(26B total, ~4B active)* | **~16–18 GB** (`Q4_K_M` / `AWQ`) | **~54+ GB** (`BF16`) | Best balance of high Bangla/English clinical reasoning and active speed. |
| **`faster-whisper large-v3-turbo`** | **~1.5 GB** (`int8`) | **~2.5 GB** (`float16`) | Can also run in **~1.5 GB System RAM (CPU)** to save GPU VRAM entirely. |
| **`PaddleOCR` (`PP-OCR` / `PP-Structure`)** | **0 GB VRAM** (run mobile `det+rec` on CPU, ~1–4 GB RAM) | **11–21+ GB VRAM** *(if full PP-StructureV3 + formula models loaded on GPU)* | **Disable `PP-FormulaNet`** and heavy server table models unless needed; or let multimodal MedGemma parse images directly. |

### Total Single-GPU Tiers for Hosting Everything Locally

| VRAM Tier | Example GPUs | What Runs Smoothly Together |
| :--- | :--- | :--- |
| **8 GB VRAM** *(Minimum Viable)* | RTX 3060 Ti / RTX 4060 / RTX 3070 | `MedGemma 4B` (`Q4_K_M`, ~5–6 GB) + `faster-whisper large-v3-turbo` (`int8` ~1.5 GB on GPU or CPU) + `PyMuPDF`/mobile `PaddleOCR` on CPU. Single-user / low concurrency. |
| **12–16 GB VRAM** *(Sweet Spot)* | RTX 3060 12GB / RTX 4060 Ti 16GB / NVIDIA T4 16GB | `MedGemma 4B` (`Q6_K`/`Q8_0` or `FP16` with larger context) + `faster-whisper` (`fp16` ~2.5 GB) simultaneously with safe KV-cache headroom. |
| **24 GB VRAM** *(Full Production Local)* | RTX 3090 / RTX 4090 / NVIDIA L4 / A10G | **`MedGemma 2 26B-MoE` (`Q4`/`AWQ`, ~16–18 GB)** + **`faster-whisper large-v3-turbo` (`fp16`, ~2.5 GB)** + lightweight GPU OCR/table models all resident at once. |

### Specific Tuning Profile for **RTX 2060 Super (8 GB VRAM, Turing SM 7.5)**
- **Use `Ollama` or `llama.cpp` (`llama-server`) instead of `vLLM`:** Turing (SM 7.5) lacks native `bfloat16` Tensor Cores and FlashAttention-2 (Ampere SM 8.0+); `llama.cpp`/Ollama runs `Q4_K_M` GGUF + `FP16` compute cleanly without vLLM's 90% VRAM pre-allocation collisions.
- **Pin ONLY MedGemma 4B (`Q4_K_M`) in GPU VRAM (~4.5–5.8 GB with `8192` context + vision encoder):** Leaves ~2 GB safety headroom for OS/display and image activations so prescription photos never trigger CUDA OOM.
- **Keep `faster-whisper large-v3-turbo` (`int8`, ~1.5–2.4 GB RAM) & `PyMuPDF` / mobile `PaddleOCR det+rec` on CPU RAM:** A short Silero-VAD-trimmed voice clip finishes quickly on CPU without stealing GPU VRAM from MedGemma.
- **Optional burst to Modal (`$30/mo` free credits):** If `MedGemma 2 4B` struggles on ultra-messy Bengali handwritten prescriptions, burst only Tier C prescription VLM calls to **`MedGemma 2 26B-MoE`** on Modal while keeping everything else local on the 2060 Super.
