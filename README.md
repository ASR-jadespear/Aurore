# Project Aurore

**Project Aurore** is a database-first **patient care navigation and medical record management** academic prototype (`v0.2` RDBMS Core + **Feature 1** Bilingual Medical Reasoning & Voice/Symptom Intake).

- Every patient, doctor, clinic, schedule slot, prescription, observation, and care pathway in this repository is **synthetic demonstration data**.
- Aurore **never generates medical diagnoses or autonomous prescriptions**. Clinical pathways are clearly labeled non-diagnostic mock navigation guides.
- **Zero AI dependencies are required to boot or pass CI.** When external MedGemma (`Ollama` / `vLLM`) or Whisper ASR (`worker/asr`) services are unconfigured or offline, Aurore runs safely on its PostgreSQL-backed deterministic medical reasoning engine.

---

## Key Capabilities

### 1. Feature 1 — Bilingual Medical Reasoning & Care Navigation (`/assessment`)
- **English, বাংলা & Banglish Intake:** Speak or type free-form symptom descriptions (`MediaRecorder` Opus/AAC capture + optional [ASR worker](worker/asr/README.md) or direct typing).
- **Negation-Aware Safety & Clinical Reasoning ([`safety.py`](backend/aurore/safety.py)):**
  - Deterministic red-flag pre-screen & post-LLM validation gate (immediate `999` / ER escalation on warning signs; never triggers false escalation on negated mentions such as `"no chest pain"` or `"বুকে ব্যথা নেই"`).
  - Extracts clinical modifiers (duration, course/progression, context triggers such as contact-lens or screen use, and verified negative symptoms).
  - Runs PostgreSQL `pg_trgm` fuzzy matching against the seeded EN/বাংলা/Banglish `symptom_lexicon`.
  - Supports adaptive 2-round clarifying follow-ups, `routine` vs `prompt` (`24–48h`) urgency scoring, differential category-fit comparison bars, visit-prep questions, warning watch-outs, copyable clinical handoff briefs, and inline matching doctor previews.
- **Optional MedGemma Adapter ([`inference.py`](backend/aurore/inference.py)):**
  - Works with both OpenAI-compatible `/v1/chat/completions` (`vLLM`, `llama-server`, Modal) and Ollama `/api/chat`, with automated PII masking (`redact_pii`), 3-failure / 60s circuit breaker, and live reachability checks (`GET /api/ai/probe`).
- **Atomic Appointment Booking ([`appointments.py`](backend/aurore/appointments.py)):**
  - Row-locked `FOR UPDATE` reservation + PostgreSQL partial unique index preventing double-booking under concurrency.

### 2. Core `v0.2` RDBMS, Auth, RLS & Role Portal (`/portal`)
- **32-Table 3NF Schema + `observation_daily_summary` ([`0004`](backend/migrations/versions/0004_core_32_table_3nf_schema.py)):** Complete normalized entities for identity, verified providers, `btree_gist` non-overlapping availability slots (`ex_availability_slot_no_overlap`), intake rules, consultations, prescriptions, medication schedules, dose events, health observations, follow-ups, access grants, and append-only audit logs.
- **PL/pgSQL Routines, Triggers, Views & RLS ([`0005`](backend/migrations/versions/0005_routines_triggers_views_rls.py)):**
  - Functions `fn_next_due_at`, `fn_recorded_adherence`, `fn_doctor_match_score`.
  - Transaction-controlled procedures `pr_reserve_appointment`, `pr_confirm_prescription`, `pr_finalize_consultation` invoked via autocommit `CALL`.
  - Triggers `TR-01..TR-04` (including `AFTER INSERT STATEMENT ... REFERENCING NEW TABLE` batch observation summaries), 6 reporting views (`V01..V06`), and 4 PostgreSQL least-privilege roles (`aurore_patient_db`, `aurore_doctor_db`, `aurore_admin_db`, `aurore_report_db`) enforced with Row-Level Security.
- **Auth & Role Consoles ([`auth.py`](backend/aurore/auth.py), [`v2_api.py`](backend/aurore/v2_api.py), [`portal-page.tsx`](frontend/src/pages/portal-page.tsx)):**
  - Argon2id password hashing + HS256 JWT sessions (`/api/auth/register`, `/api/auth/login`, `/api/auth/me`) and Patient, Doctor, and Admin RLS-scoped consoles.

### 3. `v0.1` Guided Care Navigator & Offline-Ready PWA
- Overview dashboard (`/`), deterministic 10-question branching questionnaire (`/assessment?mode=guided`), doctor discovery & filters (`/recommendations`), assessment & intake timeline (`/history`), and installable PWA manifest/service worker (`manifest.webmanifest`, `sw.js`).

---

## Prerequisites

- **Python** `3.11+` (tested on Python `3.14`)
- **Node.js** `22.18+` and `npm`
- **PostgreSQL 17** via **Docker Compose** (recommended) or a local PostgreSQL instance with `pg_trgm` and `btree_gist` support
- *(Optional)* **Docker** + **NVIDIA Container Toolkit** only if building full containers or GPU ASR worker

---

## Build & Run Locally (Development)

> Keep the `v0.1`/Feature 1 local demo endpoints on loopback (`127.0.0.1` / `localhost`). Browser requests from Vite proxy `/api/*` to `http://127.0.0.1:8000` and supply `X-Aurore-Demo: local`.

### 1. Start PostgreSQL

From the repository root:

```bash
docker compose up -d --wait postgres
```

PostgreSQL listens on `127.0.0.1:54321` (database `aurore`, user `aurore`, password `aurore_local`, persistent volume `aurore-pg`).

### 2. Install Backend, Migrate (`0001`–`0007`), Seed & Start FastAPI

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt

cp .env.example .env   # optional reference for MEDGEMMA_BASE_URL / ASR_BASE_URL
export DATABASE_URL=postgresql+psycopg://aurore:aurore_local@127.0.0.1:54321/aurore

python -m alembic upgrade head
python -m aurore.seed
python -m uvicorn aurore.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Notes:
- Re-running `python -m aurore.seed` is idempotent and refreshes future slot windows relative to today's UTC date (or pass `--as-of YYYY-MM-DD`).
- For production-only Python dependencies (without `pytest`/`httpx` test extras), install `requirements.txt` instead of `requirements-dev.txt`.
- Verify the API quickly in another terminal:

```bash
curl -s http://127.0.0.1:8000/readyz
curl -s -H 'X-Aurore-Demo: local' http://127.0.0.1:8000/api/ai/status
```

### 3. Install Frontend & Start Vite Dev Server

In a second terminal from the repository root:

```bash
cd frontend
npm ci
npm run dev -- --strictPort
```

Open **[http://127.0.0.1:5173](http://127.0.0.1:5173)** (or go directly to `/assessment`, `/recommendations`, `/history`, or `/portal`). Interactive OpenAPI docs are served at **[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)**.

### Seeded `/portal` Accounts (Synthetic)

All pre-seeded demo portal accounts share the password **`AuroreDemo2026!`**:

| Role | Email | Notes |
| :--- | :--- | :--- |
| **Patient** | `alex@aurore.local` | Timeline, adherence, grants & booking |
| **Patient** | `nabila@aurore.local` | Separate RLS-isolated patient tenant |
| **Doctor** | `mina@aurore.local` | Verified (`General medicine`), access-grant scoped |
| **Doctor** | `maya@aurore.local` | Verified (`Ophthalmology` + `General medicine`) |
| **Doctor** | `sami@aurore.local` | Unverified doctor fixture for Admin verification |
| **Admin** | `admin@aurore.local` | Provider verification & `aurore_report_db` analytics |

---

## Build & Run with Docker Compose Profiles

[compose.yaml](compose.yaml) provides multi-stage Docker builds (`backend/Dockerfile`, `frontend/Dockerfile` with Caddy, and `worker/asr/Dockerfile*`):

| Profile | Command | Services & Ports |
| :--- | :--- | :--- |
| **Default** | `docker compose up -d --wait postgres` | PostgreSQL 17 on `127.0.0.1:54321` |
| **Full stack** | `docker compose --profile full up -d --build` | Postgres + one-shot Alembic migration/seed + FastAPI (`127.0.0.1:8000`) + Caddy PWA (`127.0.0.1:8088`) |
| **Voice ASR (CPU)** | `docker compose --profile asr-cpu up -d --build` | `faster-whisper` (`small`, INT8) on `127.0.0.1:8001` |
| **Voice ASR (GPU)** | `docker compose --profile asr-gpu up -d --build` | `faster-whisper` (`large-v3-turbo`, CUDA INT8) on `127.0.0.1:8001` |

To connect optional live AI or voice transcription to the backend, set these environment variables (see [`backend/.env.example`](backend/.env.example)):

```env
MEDGEMMA_BASE_URL=http://127.0.0.1:11434/v1   # or raw Ollama root http://127.0.0.1:11434
MEDGEMMA_MODEL=medgemma2
MEDGEMMA_API_KEY=
MEDGEMMA_TIMEOUT_SECONDS=15
ASR_BASE_URL=http://127.0.0.1:8001
ASR_TIMEOUT_SECONDS=25
AURORE_JWT_SECRET=change-me-outside-local-dev
```

---

## Testing, Linting & Production Builds

### Backend & ASR Worker Tests (`pytest`)

Backend integration tests create temporary isolated schemas on a dedicated PostgreSQL test database. Create `aurore_test` once:

```bash
docker compose exec -T postgres createdb -U aurore aurore_test
```

Run the full backend + ASR worker test suite (44 tests):

```bash
cd backend
TEST_DATABASE_URL=postgresql+psycopg://aurore:aurore_local@127.0.0.1:54321/aurore_test \
  .venv/bin/python -m pytest -v tests ../worker/asr/tests
```

### Bangladesh Synthetic Development Dataset

The [Bangladesh synthetic development seeder](docs/bangladesh-seeder.md) populates the patient navigator and portals with fictional providers across all 64 districts.

### Scale Benchmark Seeder (`343,715` Operational Rows) & `EXPLAIN` Plans

Run the deterministic set-based PostgreSQL benchmark generator and capture `EXPLAIN (ANALYZE, BUFFERS)` for `Q01`, `Q02`, and `Q04`:

```bash
cd backend
DATABASE_URL=postgresql+psycopg://aurore:aurore_local@127.0.0.1:54321/aurore \
  .venv/bin/python -m aurore.benchmark_seed --scale quick --explain

# Full 343,715-row dataset + JSON report export:
DATABASE_URL=postgresql+psycopg://aurore:aurore_local@127.0.0.1:54321/aurore \
  .venv/bin/python -m aurore.benchmark_seed --scale full --explain --out benchmark_report.json
```

### Frontend Tests, Lint, Typecheck & Production Build

```bash
cd frontend
npm test        # node --test tests/*.test.ts (25 unit tests)
npm run lint    # oxlint
npm run typecheck
npm run build   # tsc -b && vite build -> frontend/dist/
npm run preview # preview production build at http://127.0.0.1:4173
```

For standalone browser-only UI development without PostgreSQL/FastAPI:

```bash
cd frontend
VITE_AURORE_DATA_MODE=mock npm run dev
```

---

## Repository Structure

```text
.
├── AGENTS.md                 # Engineering, clinical safety, and PostgreSQL rules
├── QA-CHECKLIST.md           # Manual patient journey & failure-state verification
├── compose.yaml              # Postgres + full-stack + ASR CPU/GPU Docker profiles
├── backend/
│   ├── Dockerfile
│   ├── alembic.ini
│   ├── requirements.txt / requirements-dev.txt
│   ├── migrations/versions/  # 0001 (v0.1) .. 0007 (expanded database schema)
│   ├── aurore_schema.sql     # Expanded PostgreSQL schema
│   ├── aurore/
│   │   ├── main.py           # FastAPI app, /healthz, /readyz, /api/*, routers
│   │   ├── safety.py         # Bilingual negation, red-flag gates, medical reasoning
│   │   ├── inference.py      # OpenAI/Ollama MedGemma client + PII mask + breaker
│   │   ├── intake.py / voice.py / appointments.py / assessments.py / discovery.py
│   │   ├── core_models.py / auth.py / rls.py / v2_api.py / core_seed.py / benchmark_seed.py
│   └── tests/                # DB integration, safety/inference, and Phase 1 RLS tests
├── frontend/
│   ├── Dockerfile / Caddyfile / vite.config.ts
│   ├── public/               # manifest.webmanifest + offline shell sw.js
│   ├── src/
│   │   ├── pages/            # dashboard, assessment, recommendations, history, portal
│   │   ├── components/       # UI primitives, symptom-intake-panel, doctor-directory
│   │   └── features/         # symptom-intake, assessment, doctor-discovery, portal
│   └── tests/                # Frontend domain & reasoning unit tests
├── worker/asr/               # Standalone FFmpeg + faster-whisper microservice + tests
└── docs/                     # Architecture, AI stack, RDBMS evolution, dual-PC guides
```

---

## Expanded database schema

Alembic revision `0007` installs [backend/aurore_schema.sql](backend/aurore_schema.sql) in the `aurore` schema. It covers consent, versioned intake protocols, facility status, booking and record sharing, reviewed document extraction, reminders, library publishing, alerts, and audit history. The portal and guided-care demo continue to use the upstream migrations in `public`.

Run `python -m alembic upgrade head` with the Compose database owner. Earlier local databases that installed the platform schema as revision `0002` are reconciled during the upgrade. The existing tables and records are retained. Revision `0007` has no automatic downgrade.

- `GET /api/facilities?district=Dhaka` returns listed facilities with service and contact details, when available. Seeded facilities are marked fictional, with operational status unknown.
- `GET /api/library/articles?language=bn&search=...` returns published articles with their sources. A fresh database has an empty library.

The API uses the read-only `aurore_directory` database role for these endpoints. A separate non-owner API login needs membership in that role. Use the [patient journey QA checklist](QA-CHECKLIST.md) to rehearse the demo.

## API Overview

| Group | Key Endpoints |
| :--- | :--- |
| **Health & AI** | `GET /healthz`, `GET /readyz`, `GET /api/ai/status`, `GET /api/ai/probe` |
| **Feature 1 Intake & Voice** | `POST /api/voice/transcribe`, `POST /api/intake/analyze` |
| **Demo Navigator & Booking** | `POST /api/assessments`, `GET /api/assessments/{id}/next-question`, `POST /api/assessments/{id}/answers`, `GET /api/patients/{id}/history`, `POST /api/patients/{id}/reset-demo`, `GET /api/doctors`, `POST /api/appointments`, `POST /api/appointments/{id}/cancel` |
| **Auth & RLS (`v0.2`)** | `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`, `/api/v2/*` (Patient timeline & dose events, Doctor consultation & Rx confirmation, Admin verification & analytics) |

---

## Troubleshooting

| Observation | Fix |
| :--- | :--- |
| Port `8000` refuses requests or Vite `/api` returns `502` | Start FastAPI (`uvicorn aurore.main:app --host 127.0.0.1 --port 8000`) with `DATABASE_URL` exported. |
| `503 The demo database is unavailable` | Ensure PostgreSQL is running (`docker compose up -d --wait postgres`) and `DATABASE_URL` matches port `54321`. |
| `404 Demo patient not found` or missing columns/tables | Run `python -m alembic upgrade head && python -m aurore.seed` against the same `DATABASE_URL`. |
| `403 Local demo header required` when using `curl` | Include `-H 'X-Aurore-Demo: local'` on `/api/*` requests. Use `http://127.0.0.1:5173` in the browser so Vite proxies automatically. |
| `pytest` complains `aurore_test` does not exist | Run `docker compose exec -T postgres createdb -U aurore aurore_test` once. |
| Voice button disabled or ASR offline badge shown | Browser mic capture requires `localhost`/`https`; ASR transcription requires running `worker/asr` (`--profile asr-cpu` or `asr-gpu`) with `ASR_BASE_URL` set, or type symptoms directly. |

---

## Further Documentation

- [docs/CLINICAL_SAFETY_PROTOCOLS.md](docs/CLINICAL_SAFETY_PROTOCOLS.md) — clinical emergency triage, crisis helpline, negation, and LLM safety protocol compliance
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — system topology, PWA shell, safety & isolation boundaries
- [docs/DATABASE_AND_RDBMS_EVOLUTION.md](docs/DATABASE_AND_RDBMS_EVOLUTION.md) — 32-table 3NF baseline, triggers, RLS, and AI/OCR schema alignment
- [docs/AI_RESEARCH_AND_STACK.md](docs/AI_RESEARCH_AND_STACK.md) — MedGemma, Whisper ASR, and OCR model selection & quantization notes
- [docs/DOCKER_AND_SCALABILITY.md](docs/DOCKER_AND_SCALABILITY.md) — container profiles and scaling design
- [docs/IMPLEMENTATION_ROADMAP.md](docs/IMPLEMENTATION_ROADMAP.md) — phased delivery plan (`v0.1` → `v1.0`)
- [docs/PC1_SETUP_GUIDE.md](docs/PC1_SETUP_GUIDE.md) & [docs/PC2_SETUP_GUIDE.md](docs/PC2_SETUP_GUIDE.md) — dual-PC GPU/Tailscale deployment guides
- [QA-CHECKLIST.md](QA-CHECKLIST.md) — manual patient journey & error-state rehearsal checklist
