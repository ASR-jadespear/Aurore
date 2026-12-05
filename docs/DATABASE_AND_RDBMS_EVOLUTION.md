# PostgreSQL 3NF Evolution & RDBMS Rubric Compliance

Project Aurore is explicitly a **database-first** system (`AGENTS.md` and `Project_Aurore_Design_Report.pdf` §7). Adding MedGemma, voice transcription, and prescription/lab OCR must **strengthen**—never circumvent—the PostgreSQL normalization, transaction control, triggers, Row-Level Security (RLS), and query optimization requirements.

---

## 1. Bridging `v0.1` (17 Tables) → Full Baseline (32 Tables) → AI/OCR Extensions

### Current `v0.1` Migration State (`0001_initial_normalized_demo_schema.py`)
`v0.1` already enforces strong relational constraints (`PK`, `FK`, `CHECK`, partial unique index `uq_doctor_primary_specialty`, composite FKs on `(question_id, option_value)`) across 17 tables covering assessment traversal and doctor lookup:
- `demo_patients`, `specialties`, `consultation_categories`, `category_specialties`
- `questions`, `question_options`, `consultation_rules`, `rule_options`, `rule_evidence`, `questionnaires`, `question_transitions`
- `assessment_sessions`, `assessment_answers`
- `facilities`, `doctors`, `doctor_specialties`, `available_slots`

### Next Migration Phase (`0002`–`0004`): Completing the 32-Table Design Report Baseline
Evolve incrementally via Alembic migrations (never editing `0001` retroactively once shared):

1. **Identity & Directory Upgrade (`0002_identity_and_scheduling`):**
   - `user_account` (UUID PK, Argon2id `password_hash`, `role_code IN ('patient','doctor','admin')`, `status`)
   - `patient_profile` (1:1 with `user_account`, `birth_year`, `preferred_language` `'en'|'bn'`)
   - `doctor_profile` (`registration_no` UQ, `verified` boolean DEFAULT `false`)
   - Upgrade `facility` (add `latitude`, `longitude`, freshness timestamp) and `availability_slot` (`starts_at`, `ends_at`, `CHECK (ends_at > starts_at)`, PostgreSQL `btree_gist` `EXCLUDE USING gist` preventing overlapping active doctor slots)
   - `appointment` with **partial unique index** `UNIQUE (slot_id) WHERE status = 'confirmed'` (guarantees `DB-14` / `SW-05` zero double-booking under concurrency)
2. **Knowledge Graph & Governance Upgrade (`0003_knowledge_rls_and_records`):**
   - `complaint_category`, `symptom`, `condition_group`, `knowledge_source`, `condition_symptom`, `care_category`, `category_specialty`, `rule_set`, `decision_rule` (bilingual `_en`/`_bn` fields + versioned rule sets)
   - `intake_session`, `session_answer`, `referral_result` (with trigger validating `option_id` belongs to `question_id`)
   - `consultation`, `medical_document`, `prescription`, `prescription_item`, `medication_schedule`, `dose_event`, `health_observation`, `follow_up`
   - `record_access_grant` (time-bounded patient-to-doctor sharing + revocation) and append-only `audit_event` (metadata-only diffs, never storing protected clinical prose)
3. **Routines, Triggers, Views & RLS (`0004_routines_triggers_rls`):**
   - **Functions (`DB-09`):** `fn_next_due_at`, `fn_recorded_adherence`, `fn_doctor_match_score`
   - **Procedures (`DB-10`):** `pr_reserve_appointment`, `pr_confirm_prescription`, `pr_finalize_consultation` (called via `CALL` outside enclosing transactions with explicit `COMMIT`/rollback and specific SQLSTATE exception handling; never `WHEN OTHERS THEN NULL`)
   - **Triggers (`DB-11`):**
     - `TR-01`: `BEFORE INSERT/UPDATE ROW` on `medication_schedule`
     - `TR-02`: `AFTER UPDATE ROW` on `prescription_item` → `audit_event`
     - `TR-03`: `AFTER INSERT STATEMENT` on `health_observation REFERENCING NEW TABLE AS inserted_rows` → updates `observation_daily_summary` regardless of batch size (1 / 100 / 1,000 rows)
     - `TR-04`: `AFTER UPDATE ROW` on `appointment` → `audit_event`
   - **Roles & RLS (`DB-17`):** `aurore_patient_db`, `aurore_doctor_db`, `aurore_admin_db`, `aurore_report_db` (views owned carefully with `security_invoker = true` so views never bypass RLS!).

---

## 2. Minimal 3NF Schema Extensions for AI, Voice & OCR

Rather than stuffing raw JSON blobs everywhere or breaking 3NF, add only **five clean relational tables** alongside `medical_document`, `intake_session`, and `health_observation`:

### A. Document OCR, Classification & Staging (`Feature 2`)
Extend `medical_document` (from Design Report §6.1) with object storage & extraction lifecycle metadata:
- `document_type`: `CHECK (document_type IN ('prescription', 'lab_report', 'imaging_report', 'discharge_summary', 'other'))`
- `storage_key` (S3/MinIO object key), `mime_type`, `sha256_hex`, `file_size_bytes`
- `extraction_status`: `CHECK (extraction_status IN ('uploaded', 'queued', 'processing', 'pending_confirmation', 'confirmed', 'rejected', 'failed'))`

Add normalized staging tables so **unconfirmed OCR output stays isolated** until the user/doctor approves:

1. **`document_extraction_run`** (tracks *how* a document was processed — provenance & auditability):
   - `extraction_id` UUID PK
   - `document_id` UUID FK → `medical_document`
   - `pipeline_tier` TEXT CHECK (`'pymupdf_text' | 'paddleocr_table' | 'medgemma_vlm'`)
   - `model_version` TEXT (e.g., `'medgemma-2-E4B-it'`, `'pp-ocrv5'`)
   - `predicted_doc_type` TEXT, `classification_confidence` NUMERIC(4,3)
   - `raw_text_storage_key` TEXT NULL (keep large OCR text/markdown out of hot relational rows or in compressed object key)
   - `created_at` TIMESTAMPTZ, `duration_ms` INT

2. **`document_extracted_field`** (normalized extracted line items awaiting human confirmation):
   - `field_id` UUID PK
   - `extraction_id` UUID FK → `document_extraction_run`
   - `target_entity` TEXT CHECK (`'prescription_item' | 'health_observation' | 'document_header'`)
   - `field_name` TEXT (`'medicine_text'`, `'dose_amount'`, `'recurrence_code'`, `'observation_type'`, `'reading'`, `'unit'`, `'observed_at'`, etc.)
   - `extracted_value` TEXT, `normalized_value` TEXT NULL
   - `confidence` NUMERIC(4,3) CHECK (`confidence BETWEEN 0 AND 1`)
   - `confirmed_value` TEXT NULL, `confirmed_by` UUID FK → `user_account` NULL, `confirmed_at` TIMESTAMPTZ NULL

**Why this matters:**
- When a user taps **Confirm Prescription** on their phone, a stored procedure validates `confirmed_value` fields and atomically calls `pr_confirm_prescription` → creating official `prescription`, `prescription_item`, `medication_schedule`, and `dose_event` rows in one transaction.
- When a user taps **Confirm Lab Report**, confirmed numeric measurements insert into `health_observation` in a single batch `INSERT`, automatically firing statement trigger `TR-03` (`AFTER INSERT STATEMENT ... REFERENCING NEW TABLE`) to update `observation_daily_summary`!

### B. Voice + MedGemma Intake Provenance (`Feature 1`)
Extend `intake_session` with:
- `intake_mode` TEXT CHECK (`'deterministic_rule' | 'medgemma_assisted'`) DEFAULT `'deterministic_rule'`
- `input_channel` TEXT CHECK (`'form' | 'text' | 'voice_verified'`) DEFAULT `'form'`

Add one normalized trace table:
3. **`ai_intake_trace`** (keeps `intake_session` lean while preserving full clinical safety traceability):
   - `trace_id` UUID PK
   - `session_id` UUID FK → `intake_session` (1:1 or 1:0..*)
   - `asr_model` TEXT NULL (`'faster-whisper-large-v3-turbo'` | `'medasr'` | NULL)
   - `user_verified_transcript` TEXT NULL (stored only after patient taps verify; audio file expires in S3)
   - `llm_model` TEXT (`'medgemma-2-E4B-it'`, etc.)
   - `prompt_version` TEXT
   - `red_flags_triggered` BOOLEAN NOT NULL DEFAULT `false`
   - `uncertainty_level` TEXT CHECK (`'low' | 'medium' | 'high'`)
   - `mapped_category_id` SMALLINT FK → `care_category` NULL
   - `fallback_used` BOOLEAN NOT NULL DEFAULT `false`
   - `created_at` TIMESTAMPTZ NOT NULL

### C. Normalized Reference Catalog & Background Jobs
4. **`reference_catalog_term`** (lightweight local medication & lab biomarker normalization lookup):
   - `term_id` INT PK
   - `term_kind` TEXT CHECK (`'medication' | 'lab_test' | 'symptom_alias'`)
   - `canonical_name` TEXT NOT NULL, `alias_text` TEXT NOT NULL, `default_unit` TEXT NULL
   - Indexed with PostgreSQL **`pg_trgm` GIN index** (`gin_trgm_ops`) for sub-10ms fuzzy lookup of OCR typos (e.g. `"Hemoqlobin"` → `"Hemoglobin"`, `"Napa 5OO"` → `"Paracetamol 500 mg"`).

5. **`background_job`** (supports zero-Redis `SKIP LOCKED` queue mode or outbox audit for ARQ/Redis):
   - `job_id` UUID PK, `job_type` TEXT (`'ocr_document' | 'voice_transcribe' | 'ai_intake'`), `status` TEXT (`'queued' | 'running' | 'succeeded' | 'failed'`), `attempts` INT, `run_after` TIMESTAMPTZ, `payload_ref_id` UUID, `error_code` TEXT NULL, `created_at` TIMESTAMPTZ, `finished_at` TIMESTAMPTZ NULL
   - Partial index on `(run_after) WHERE status = 'queued'` for instant `FOR UPDATE SKIP LOCKED` polling.

---

## 3. Preserving the 343,715-Row Benchmark & `EXPLAIN (ANALYZE, BUFFERS)` Evidence

- Keep the synthetic data generator (`backend/aurore/seed.py` / SQL seed script) deterministic (`--as-of` / fixed random seed) and reproducible at **343,715 operational rows** across the 15 operational tables in Design Report §8.1.
- Capture `EXPLAIN (ANALYZE, BUFFERS)` **before and after** indexing for `Q01` (patient timeline), `Q02` (verified doctor search with `fn_doctor_match_score`), and `Q04` (historical prescriptions + documents) at identical row counts and parameter shapes (`DB-08`).
- Ensure new AI/OCR tables (`document_extraction_run`, `ai_intake_trace`) sit behind foreign keys and partial indexes so core patient timeline queries (`Q01`, `V01`) stay fast (`p95 < 500 ms` local target, typically `< 30 ms` indexed).
