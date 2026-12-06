# Implementation Roadmap, Team Plan & Change Control

This roadmap sequences the evolution from `Aurore v0.1` (current repository) to the full RDBMS-compliant, mobile-first, AI- & OCR-enabled personal health and care navigation platform.

---

## 1. Guiding Delivery Strategy

1. **Build the RDBMS + Mobile Foundation First:** Complete the 32-table 3NF PostgreSQL schema, authentication/RLS, atomic booking (`pr_reserve_appointment`), and PWA shell before wiring AI/OCR endpoints. That guarantees both course rubrics (`Software Dev` + `RDBMS`) stay green at every milestone.
2. **Feature-Flag AI Behind Clean Adapters:** Keep `v0.1`'s deterministic questionnaire (`backend/aurore/assessments.py`) and doctor discovery (`backend/aurore/discovery.py`) working continuously with zero AI dependency required to boot or pass CI.
3. **Ship the Two Core AI Features in Vertical Slices:**
   - **Slice 1 (Feature 1):** Voice capture → verified transcript → MedGemma structured symptom intake → deterministic red-flag/category validation → verified doctor match & 1-tap booking.
   - **Slice 2 (Feature 2):** Mobile camera/PDF upload → MinIO presigned storage → 3-tier OCR & classification → `pending_confirmation` review UI → atomic `pr_confirm_prescription` / `health_observation` commit → medication schedule reminders & health charts.

---

## 2. Phased Implementation Plan

### Phase 0 — Governance & Baseline Hardening (Week 1)
- [ ] Present Change Request CR-001 (see Section 5 below) to Software Development and RDBMS instructors for formal sign-off per PDF §1.1 & §12.1.
- [x] Add multi-stage `Dockerfile` for `api` (`backend/Dockerfile`) and `edge` (`frontend/Dockerfile` with Caddy + React static build) plus Docker Compose profiles (`full`, `asr-cpu`, `asr-gpu`).
- [ ] Set up structured CI pipeline (`pytest` against ephemeral PostgreSQL, `npm test`, `npm run lint`, `npm run typecheck`, `npm run build`, Docker image build check).

### Phase 1 — Core RDBMS 32-Table Schema, Auth, RLS & Mobile PWA (`v0.2`)
- [ ] **Migrations (Auth/RLS/Full 32-Table Baseline):** Implement `user_account`, `patient_profile`, `doctor_profile`, `availability_slot` (exclusion constraint), full bilingual knowledge tables, `consultation`, `medical_document`, `prescription`, `prescription_item`, `medication_schedule`, `dose_event`, `health_observation`, `follow_up`, `record_access_grant`, and append-only `audit_event`. *(Note: `appointments` partial unique confirmed index and `pg_trgm` `symptom_lexicon` are already live in `0002`–`0003`.)*
- [ ] **PL/pgSQL Routines & Triggers:** Implement `FN-01`..`FN-03`, `PR-01`..`PR-03`, `TR-01`..`TR-04` (including `REFERENCING NEW TABLE` multi-row statement trigger), 6 reporting views (`V01`..`V06`), and 4 DB roles with RLS (`DB-17`).
- [ ] **Auth & Role Dashboards (`SW-01`, `SW-10`):** Argon2id login + JWT session + role dashboards. *(PWA `manifest.webmanifest` + `sw.js` offline shell and EN/বাংলা intake toggle are already active.)*

### Phase 2 — Feature 1: Voice + MedGemma Symptom Recognition & Doctor Navigation (`v0.3`)
- [x] **Inference Adapter:** Implement `InferenceClient` (OpenAI-compatible JSON schema client supporting Ollama, `llama-server`, vLLM, or Modal) + 3-failure / 60s circuit breaker + deterministic fallback.
- [x] **Safety Gate:** Implement deterministic EN/BN/Banglish + PostgreSQL `pg_trgm` `symptom_lexicon` red-flag pre-screen + post-MedGemma `care_category` validator (`ai_intake_traces` audit logging).
- [x] **Mobile Voice Input (`SW-11`):**
  - Browser `MediaRecorder` runtime MIME detection (`audio/webm;codecs=opus` vs `audio/mp4`) + Web Audio level meter.
  - Standalone PC 2 worker (`worker/asr`): FFmpeg `16kHz` WAV normalization → `faster-whisper large-v3-turbo` (INT8) for EN/BN/Banglish.
  - Mobile "Verify & Edit Transcript" card before sending to MedGemma.
- [x] **End-to-End Flow:** Speak/type symptoms → 0–3 clarifying taps → transparent non-diagnostic care category + explanation (EN/BN) → single-query batched doctor search → atomic slot booking (`appointments` `FOR UPDATE` + partial unique index).

### Phase 3 — Feature 2: Hybrid OCR, Classification & Personal Health App (`v0.4`)
- [ ] **Object Storage & Mobile Camera Pipeline:**
  - Add MinIO (`compose.yaml` `storage`) + presigned upload/download API (`SHA-256` dedup, 10 MB upload cap).
  - Mobile camera capture UI with guide frame, EXIF auto-orient, blur/resolution warning, and client-side WebP/JPEG compression (`<= 400 KB`).
- [ ] **Async Queue & SSE Progress:** Standardize on PostgreSQL `background_job` (`FOR UPDATE SKIP LOCKED` + `LISTEN/NOTIFY`, avoiding Redis overhead) + `/api/jobs/{id}/events` SSE stream.
- [ ] **Lean Adaptive OCR Pipeline:**
  - Tier A: `PyMuPDF` + `pdfplumber` for digital diagnostic PDFs.
  - Tier B/C: `MedGemma` multimodal VLM (`2 E4B` / `1.5 4B` / `26B-MoE`) for scanned lab tables & handwritten/mixed Bangla-English prescriptions (with optional `PaddleOCR` table pre-pass).
  - Normalize extracted drugs & lab tests against `reference_catalog_term` (`pg_trgm` fuzzy match).
- [ ] **Confirmation Gate & Health App Modules:**
  - Side-by-side mobile verification screen (`pending_confirmation` → editable fields with low-confidence highlights).
  - Prescription confirm → `pr_confirm_prescription` → `medication_schedule` + `dose_event` generation → Today's Medication Plan (`Q03`), Taken/Skipped logging, PWA Web Push reminders.
  - Lab confirm → batch `health_observation` insert → fires `TR-03` daily summary → responsive time-series trend charts (`SW-08`, explicit units, zero clinical diagnosis claims).

### Phase 4 — Scale Benchmarks, Verification & Defense Closure (`v1.0`)
- [ ] Run deterministic synthetic seeder (`343,715` operational rows, `DB-18`) + synthetic mock prescriptions/lab PDFs (strictly non-real data).
- [ ] Capture before/after `EXPLAIN (ANALYZE, BUFFERS)` benchmarks (`DB-08`) on `Q01`, `Q02`, `Q04`, plus concurrency booking race tests (`DB-14`), rollback tests, trigger tests (`1/100/1000` batch rows), and RLS penetration tests (`DB-17`).
- [ ] Mobile usability walkthrough on real Android Chrome & iOS Safari phones (`320px–430px` viewport, 4G throttling, offline dose logging).

---

## 3. Team Ownership Alignment (5-Member Team)

Mapped cleanly to the leads defined in `Project_Aurore_Design_Report.pdf` (§9):

| Team Member | Primary Focus in v0.2–v1.0 | Secondary / Peer Review |
| :--- | :--- | :--- |
| **Ahnaf Irtiza Nibir** | 32-table + AI/OCR 3NF migrations (`0002`–`0004`), PL/pgSQL functions/procedures/triggers, RLS policies, `EXPLAIN` tuning | Peer review of API SQL queries & transaction boundaries |
| **Anas Ibn Aziz** | FastAPI auth (Argon2id/JWT), RLS session context middleware, presigned MinIO URLs, async worker queue & SSE, Dockerfiles | Peer review of stored procedure `CALL` autocommit driver & rollback tests |
| **Adi Islam** | Deterministic red-flag/safety engine, MedGemma `InferenceAdapter` + constrained JSON prompts, `care_category` grounding, voice ASR pipeline (`faster-whisper`/`MedASR`) | Knowledge source curation & AI safety fallback tests |
| **Abu Sayeem Rafi** | Mobile-first React PWA (`vite-plugin-pwa`), EN/BN bilingual UI, Voice recorder + Silero VAD UI, Camera crop/compression + OCR review screen, Health timeline & charts | Accessibility (`QA-CHECKLIST.md`) & mobile device testing (Android/iOS) |
| **Mehedul Hasan Prodhan** | 3-tier OCR pipeline (`PyMuPDF` + `PaddleOCR` + VLM structuring), `reference_catalog_term` normalization, medication reminders/dose tracking, 343k synthetic seeder & QA benchmarks | Synthetic prescription/lab fixtures & end-to-end integration test suite |

---

## 4. Verification & Testing Matrix

| Layer | Mandatory Verification Tests |
| :--- | :--- |
| **RDBMS / SQL** | Concurrent double-booking race test (exact 1 confirm, 1 failure); prescription rollback test; `TR-03` 1/100/1000 row batch invariants; RLS cross-patient & ungranted-doctor block tests; `DB-08` `EXPLAIN` logs. |
| **AI & Safety** | Red-flag input immediately escalates; MedGemma returning unknown category falls back cleanly; MedGemma service down (`503`/timeout) gracefully switches to `v0.1` rule graph; 0 ungrounded doctor names. |
| **OCR & Voice** | Digital PDF routed to Tier A (`PyMuPDF`), lab table image routed to Tier B (`PaddleOCR`), handwritten Rx routed to Tier C (`MedGemma` VLM); unconfirmed OCR creates 0 `medication_schedule` rows; iOS `.m4a` & Android `.webm` audio both transcribe via FFmpeg normalization. |
| **Mobile PWA** | No horizontal scroll at `320px`, `390px`, `768px`; camera upload compresses `< 500 KB`; offline cached medication plan loads without network. |

---

## 5. Change-Control Record Template (Required by Design Report §12.1)

Use this template to formally log adding MedGemma, Voice ASR, and Prescription/Lab OCR to the baseline:

```markdown
### Change Request: CR-001 — Opt-In Voice/MedGemma Care Navigation & Hybrid Prescription/Lab OCR
- **Requested / Approved By:** [Software Dev Instructor] / [RDBMS Instructor]
- **Reason:** Evolve Aurore into a mobile-first health companion with bilingual voice symptom intake (MedGemma) and prescription/lab test OCR health locker while keeping deterministic safety & RDBMS integrity.
- **Affected SW Requirements:** SW-02, SW-03, SW-06, SW-07, SW-08, SW-09 (expanded from digital PDFs to hybrid OCR with mandatory confirmation), SW-11 (promoted from STRETCH to targeted feature).
- **Affected DB Requirements:** DB-03, DB-10, DB-11, DB-14, DB-16 (all preserved; adds 5 normalized staging/trace/catalog tables without relaxing constraints or RLS).
- **Clinical Safety Invariants Preserved:**
  1. MedGemma outputs non-diagnostic care categories mapped to curated `care_category` rows only.
  2. Deterministic red-flag escalation & v0.1 rule-graph fallback remain active.
  3. All OCR extractions remain untrusted (`pending_confirmation`) until explicit user/doctor confirmation.
  4. Synthetic data only for all class demos and automated tests.
- **Reviewer Sign-Off:** [Date / Initials]
```
