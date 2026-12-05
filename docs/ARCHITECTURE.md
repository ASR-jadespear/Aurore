# System & Mobile-First Architecture

## 1. Architectural Principles

To make Project Aurore simultaneously **lightweight** (runs cleanly on a developer laptop or small cloud VM), **horizontally scalable** (handles spikes in mobile users without dropping requests), and **clinically safe** (honors every RDBMS & non-diagnostic boundary in `Project_Aurore_Design_Report.pdf`), the system is organized around five strict boundaries:

1. **Core Web/DB Plane Is Decoupled from Heavy AI/OCR Inference:**
   - The FastAPI web tier serves CRUD, deterministic rule-graph intake, doctor matching, appointment booking, and health timelines in `< 50–150 ms` using async/pooled database I/O.
   - Heavy workloads (MedGemma inference, Whisper ASR transcription, PaddleOCR/VLM document extraction) NEVER run inside FastAPI request handlers. They execute asynchronously in stateless background workers and stream progress to the mobile client via **Server-Sent Events (SSE)** or job polling.
2. **Database as Source of Truth, Object Storage for Binaries:**
   - Raw prescription photos, PDF lab reports, and temporary voice recordings never enter PostgreSQL `BYTEA` columns.
   - Mobile clients upload files directly to **S3-compatible object storage (MinIO locally, AWS S3 / Cloudflare R2 / GCS in production)** via short-lived **presigned PUT URLs**, keeping FastAPI memory usage flat (`< 150 MB` per worker). PostgreSQL stores only `storage_key`, `mime_type`, `sha256_hash`, and lifecycle state.
3. **Graceful Degradation (AI-Optional Core):**
   - Per `AGENTS.md` and Design Report §5.1, if the MedGemma or ASR endpoint is offline or overloaded, the application automatically falls back to `v0.1`'s deterministic PostgreSQL rule-graph intake (`question_transitions` / `decision_rule`) and structured manual entry.
4. **Safety & Human-in-the-Loop Gates:**
   - **Intake safety:** Deterministic red-flag keyword/rule check runs *before and after* MedGemma interpretation; uncertainty or red flags escalate to professional/emergency care pathways.
   - **OCR safety:** Unconfirmed OCR/VLM output never activates medication schedules or clinical records (`status = 'pending_confirmation'`).
5. **Mobile-First Delivery (PWA First, Native-Ready via Capacitor):**
   - Since most users access Aurore on smartphones, the React/Vite app ships as an installable **Progressive Web App (PWA)** with client-side media compression, touch-first UI, and offline-resilient timeline caching—without splitting engineering velocity across separate iOS/Android codebases.

---

## 2. High-Level System Topology

```text
+------------------------------------------------------------------------------+
|  MOBILE PHONE / DESKTOP BROWSER (React 19 + Vite + Tailwind + PWA)           |
|  - Installable Home Screen App (Service Worker + Offline Shell/Timeline)     |
|  - Client Image Compression (<400 KB WebP/JPEG, EXIF auto-orient)            |
|  - Voice Capture: Silero VAD (WASM) + MediaRecorder (Opus/WebM or AAC/MP4)   |
+--------------------------------------+---------------------------------------+
                                       | HTTPS (TLS, HTTP/2)
                                       v
+------------------------------------------------------------------------------+
|  REVERSE PROXY / EDGE (Caddy or Nginx)                                       |
|  - Static SPA/PWA assets + Brotli/Gzip + HTTP Caching                        |
|  - Rate limiting, TLS termination, max body size guards, SSE pass-through    |
+--------------------+------------------------------------+--------------------+
                     | /api/* (JSON, SSE)                 | Presigned PUT/GET
                     v                                    v
+------------------------------------+      +----------------------------------+
|  CORE API SERVICE (FastAPI)        |      |  OBJECT STORAGE (MinIO / S3)     |
|  - Auth (JWT + Argon2id)           |      |  - Encrypted buckets             |
|  - Deterministic Intake & Safety   |      |  - Prescriptions / Lab PDFs      |
|  - Doctor Match & Atomic Booking   |      |  - Ephemeral audio chunks (TTL)  |
|  - Health Locker & Reminders API   |      +-----------------+----------------+
|  - Enqueues AI/OCR/Voice jobs      |                        |
+---------+----------------+---------+                        |
          |                |                                  |
          | SQL + RLS      | Enqueue / Notify                 | Fetch object
          v                v                                  v
+--------------------+  +------------------------------------------------------+
|  POSTGRESQL 17/18  |  |  JOB QUEUE (ARQ + Redis  OR  Postgres SKIP LOCKED)   |
|  - 3NF Schema      |  +-----------------------------+------------------------+
|  - RLS & 4 Roles   |                                |
|  - Stored Procs    |                                v
|  - Audit Triggers  |  +------------------------------------------------------+
+--------------------+  |  AI & DOCUMENT WORKER POOL (Stateless Python)        |
                        |  - Tier A: PyMuPDF digital PDF extraction            |
                        |  - Tier B: PaddleOCR + PP-Structure (Lab tables)     |
                        |  - Tier C: Audio normalizer (FFmpeg) -> ASR Client   |
                        |  - Prompt builder + Pydantic validation -> MedGemma  |
                        +-------------------+----------------------------------+
                                            | OpenAI-compatible HTTP / gRPC
                                            v
                        +------------------------------------------------------+
                        |  PLUGGABLE MODEL INFERENCE TIER (GPU / Edge / Cloud) |
                        |  - MedGemma 2 E4B / 1.5 4B / 26B-MoE (vLLM / Ollama) |
                        |  - faster-whisper large-v3-turbo / MedASR            |
                        +------------------------------------------------------+
```

---

## 3. Feature 1 Flow: Voice + MedGemma Symptom Recognition & Doctor Navigation

The goal is NOT an open-ended chatbot that diagnoses disease; it is a **fast, bilingual, voice-enabled triage intake** that feeds into Aurore's verified database matching pipeline.

```text
[Patient taps Mic on Phone]
   │  1. Browser Silero VAD trims silence; MediaRecorder captures Opus/AAC chunk
   ▼
[POST /api/voice/transcribe]  ──► FFmpeg 16kHz mono WAV ──► faster-whisper / MedASR
   │  2. Returns bilingual transcript (EN / BN / Banglish) to UI for user verify/edit
   ▼
[POST /api/intake/ai-analyze]
   │  3. Step A (Deterministic Pre-Screen):
   │     Check urgent red-flag rules (chest pain, breathing distress, stroke signs, etc.)
   │     If triggered ─► immediately escalate to emergency care pathway.
   │
   │  4. Step B (MedGemma Structured Extraction):
   │     Prompt MedGemma (JSON-constrained) with:
   │       - Verified/edited patient symptom text + basic age/sex context
   │       - Allowed `symptom` IDs, `care_category` IDs, and clarifying `question` catalog
   │     MedGemma returns strictly validated JSON:
   │       {
   │         extracted_symptoms: [...],
   │         clarifying_questions: [...],   // max 2–3 mobile-friendly taps
   │         candidate_care_category: "...",
   │         uncertainty_level: "low|medium|high",
   │         patient_friendly_summary_en: "...",
   │         patient_friendly_summary_bn: "..."
   │       }
   │
   │  5. Step C (Deterministic DB Grounding — NEVER bypassed):
   │     - Validate `candidate_care_category` exists in `care_category` table
   │     - If `uncertainty_level == 'high'` or validation fails ─► escalate to General/GP
   │     - Query `category_specialty` -> `doctor_profile (verified=true)` -> `availability_slot`
   │     - Rank ONLY verified free doctors via `fn_doctor_match_score(...)`
   ▼
[Mobile UI: Transparent Navigation Result + 1-Tap Atomic Slot Booking (`pr_reserve_appointment`)]
```

### Critical Guardrails on Feature 1
- **Transcript Verification:** Users always see and can tap-edit the ASR transcript before MedGemma analyzes it (`SW-11` "Opt-in verified voice interaction").
- **Zero Hallucinated Doctors or Specialties:** MedGemma never invents doctor names, hospitals, or unreviewed medical specialties. It can only select from `care_category` IDs seeded in PostgreSQL.
- **Provenance & Auditability:** `intake_session` records whether the session ran in `deterministic_rule_v1` or `medgemma_assisted_v2` mode, storing the model version, prompt template version, extracted structured JSON, and rule trace.

---

## 4. Feature 2 Flow: Hybrid OCR, Classification & Personal Health App Locker

Patients upload paper prescriptions (often messy handwritten English medicine names + Bangla frequency instructions) and diagnostic lab reports (PDFs or photos of printed tables).

```text
[Phone Camera / File Picker]
   │  1. Client-side JS (Canvas/OffscreenCanvas):
   │     - Fix EXIF orientation, crop/auto-enhance contrast
   │     - Compress images to <= 400 KB WebP/JPEG (max 1800px long edge)
   │     - Compute SHA-256 hash to prevent duplicate uploads
   ▼
[POST /api/documents/upload-url]  ──► Returns MinIO/S3 Presigned PUT URL + `document_id`
   │  2. Phone uploads directly to Object Storage (bypasses FastAPI memory!)
   ▼
[POST /api/documents/{id}/process] ──► Enqueues OCR/Classification Job -> returns 202 Accepted
   │  (Mobile subscribes to GET /api/jobs/{job_id}/events via SSE)
   ▼
[Worker Pipeline: 3-Tier Adaptive Router]
   ├─► Is digital text PDF (selectable text layer)?
   │     YES ─► Tier A: PyMuPDF (`fitz`) + pdfplumber (~50 ms, zero GPU)
   │     NO  ─► Tier B/C (Image / Scanned PDF):
   │              1. Document Classifier + Layout Check:
   │                 `prescription` | `lab_report` | `imaging_report` | `discharge_summary`
   │              2. Lab Report / Printed Grid ─► PaddleOCR (PP-OCRv5/v6 + PP-Structure)
   │              3. Handwritten / Mixed EN-BN Rx ─► MedGemma Multimodal VLM (or fallback VLM)
   │                                                  constrained to strict JSON schema
   ▼
[Normalize & Stage — NEVER auto-activate]
   │  - Save `document_classification`, `extraction_confidence`, `raw_ocr_text`, `structured_json`
   │  - Match detected medicine strings against curated medicine/unit reference table
   │  - Set `extraction_status = 'pending_confirmation'`
   ▼
[Mobile Review Screen: Side-by-Side Photo/Crop + Editable Extracted Fields]
   │  - User (or verified Doctor) reviews flagged low-confidence fields (highlighted in amber)
   │  - Taps "Confirm & Save to Health Record"
   ▼
[Atomic PostgreSQL Commit]
   ├─► Prescription: calls `pr_confirm_prescription` ─► inserts `prescription`, `prescription_item`,
   │   `medication_schedule`, initial `dose_event` batch + `audit_event`
   └─► Lab Report: inserts normalized `health_observation` rows (test name, numeric value,
       unit, reference range, observed_at) ─► triggers daily summary refresh (`TR-03`)
```

---

## 5. Mobile-First Architecture Decisions (Phone Users First)

Because most target users are on mid-range Android phones and iPhones over 4G/variable mobile networks in Bangladesh:

1. **Progressive Web App (PWA) as Primary Target:**
   - Configured via `vite-plugin-pwa` with Workbox caching:
     - App shell & static bundles cached offline (`CacheFirst`).
     - Today's medication schedule, upcoming appointments, and last synced timeline cached in **IndexedDB** (`StaleWhileRevalidate`) so patients can check medicine timings and log doses offline, syncing when connectivity returns.
     - **Web Push Notifications** (`VAPID`) for medication dose reminders on Android & iOS 16.4+ installed PWAs, with SMS/WhatsApp webhook abstraction ready for v1+.
   - **Native Escape Hatch:** If Google Play / Apple App Store distribution is required later, wrap the exact same React + Vite bundle in **Capacitor** (`@capacitor/camera`, `@capacitor/local-notifications`) with zero backend rewrites.
2. **Mobile Bandwidth & Bundle Budget:**
   - Keep initial JS payload `< 200 KB` gzipped via React route-level `React.lazy()` code splitting (don't ship chart libraries, camera cropper, or WASM VAD in the initial landing bundle—load them lazily only when those screens open).
   - Client-side compression turns an 8 MB phone camera photo into ~250–350 KB WebP/JPEG before upload, saving ~95% cellular bandwidth and speeding up OCR turnaround.
3. **Cross-Browser Mobile Media Compatibility:**
   - Audio recording uses runtime `MediaRecorder.isTypeSupported()` probing: `audio/webm;codecs=opus` on Android Chrome and iOS 18.4+, falling back to `audio/mp4` (`.m4a`) on older iOS Safari, normalized server-side via FFmpeg.
   - Microphone & camera permissions are always triggered directly from explicit user tap gestures (required by iOS Safari).
4. **Mobile Ergonomics & Bilingual Accessibility:**
   - Sticky bottom action bar (`min-height: 48px` touch targets, `env(safe-area-inset-bottom)` padding for notched phones), single-column flows at `320px–430px` (matching `QA-CHECKLIST.md`), and toggleable **English / বাংলা** UI labels with Bengali-friendly typography (`Noto Sans Bengali` loaded cleanly alongside Geist).

---

## 6. Security, Privacy & Compliance Boundaries

- **Authentication & Sessions:** Replace `v0.1`'s `X-Aurore-Demo: local` loopback guard in v0.2+ with Argon2id password hashing (`pwdlib` / `argon2-cffi`), short-lived JWT access tokens + HttpOnly refresh cookies (or mobile-safe token rotation), and strict CORS allowlists.
- **Database Row-Level Security (RLS):** Every authenticated FastAPI request sets transaction-local PostgreSQL session context (`SET LOCAL app.current_user_id = ...; SET LOCAL app.current_role = ...;`) before executing queries under least-privilege roles (`aurore_patient_db`, `aurore_doctor_db`, `aurore_admin_db`, `aurore_report_db`).
- **PHI/PII Protection in AI & Logs:**
  - Strip patient names, phone numbers, and NID/email headers before sending prompts to external/cloud model endpoints (or keep all inference on-premise/self-hosted VPC).
  - Never write raw clinical notes, OCR full text, or transcripts into `audit_event` diffs (Design Report §2.3 & §7.3).
  - Expire temporary voice audio blobs in object storage via bucket lifecycle policies (e.g., 24-hour TTL after verified transcript confirmation).
