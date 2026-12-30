# Project Aurore — Engineering Blueprint & AI/OCR Evolution Plan

**Status:** Architecture Blueprint & Implementation Status (`v0.2` Core + Feature 1 Active; Phase 3 Feature 2 Pending)  
**Baseline Reference:** `/home/adi/Downloads/Project_Aurore_Design_Report.pdf` (Planning Baseline v1.0)  
**Current Codebase State:** `v0.2` 32-Table 3NF + RLS Core & Feature 1 Bilingual Medical Reasoning Active

---

## 1. Executive Summary

This documentation suite translates the Project Aurore design baseline (`Project_Aurore_Design_Report.pdf`) and the new product requirements into an industry-standard, mobile-first, lightweight, and horizontally scalable engineering plan.

### What Exists Today (`v0.1`)
- **Frontend:** React 19, TypeScript, Vite 8, Tailwind CSS v4, shadcn/ui + Radix UI (`frontend/src/`), with responsive drawer navigation, deterministic questionnaire traversal, doctor discovery, and local/API assessment history.
- **Backend:** FastAPI + SQLAlchemy 2.0 + Alembic + PostgreSQL 17 (`backend/aurore/`), implementing 17 normalized tables in `0001_initial_normalized_demo_schema.py` (`consultation_categories`, `specialties`, `category_specialties`, `questions`, `question_options`, `consultation_rules`, `rule_options`, `rule_evidence`, `questionnaires`, `question_transitions`, `assessment_sessions`, `assessment_answers`, `facilities`, `doctors`, `doctor_specialties`, `available_slots`, `demo_patients`).
- **Scope Guardrails Currently Enforced:** Loopback-only guard (`X-Aurore-Demo: local`), synthetic Alex Taylor profile, deterministic question transitions, no authentication, no booking writes, and no AI/ML dependencies.

### What We Are Adding Next (Two Core Flagship Capabilities)
1. **Feature 1 — Voice-Enabled Symptom Recognition & Care Navigation (MedGemma + ASR):**
   - Patients on mobile phones can speak or type free-form symptoms in **English, Bangla (বাংলা), or code-switched Banglish**.
   - **MedGemma** extracts structured symptom concepts and proposes a **non-diagnostic consultation category** (`care_category`), constrained by deterministic safety/red-flag checks and mapped strictly through reviewed database tables (`category_specialty` → verified doctors → `fn_doctor_match_score`).
   - Deterministic rule-graph intake (`v0.1` engine) remains intact as both the safety backstop and zero-GPU offline fallback.
2. **Feature 2 — Hybrid OCR, Document Classification & Personal Health App Locker (Prescriptions & Medical Tests):**
   - Mobile camera capture and digital PDF upload for **prescriptions** and **medical test / lab reports**.
   - Documents are classified, parsed via a **3-tier adaptive pipeline** (digital PDF text extraction → layout/table OCR → multimodal VLM structuring), stored in S3-compatible object storage (MinIO/S3), and staged in **`pending_confirmation`** status.
   - Only **explicitly confirmed** items activate `prescription_item` rows, `medication_schedule` / `dose_event` reminders, and longitudinal `health_observation` charts.

---

## 2. Reconciling the Design Report Baseline & Governance Rules

Before modifying code for AI/OCR features, the team must account for two mandatory rules documented in `Project_Aurore_Design_Report.pdf` and `AGENTS.md`:

| Governance Constraint | Original Baseline Rule | How This Plan Satisfies It |
| :--- | :--- | :--- |
| **Dual-Professor Gate (PDF §1.1)** | Software Dev instructor must approve deterministic expert system vs ML/LLM; until then, AI/ML cannot be claimed as built. | Keep all AI features behind an explicit **Change Request** (template in `IMPLEMENTATION_ROADMAP.md`) and implement AI as an **adapter layer** on top of the deterministic core so the system remains 100% functional if AI is disabled or offline. |
| **No Autonomous Diagnosis (PDF §2.3, §5.1; `AGENTS.md`)** | Never invent a real medical diagnosis; navigation outputs are non-diagnostic care categories; clinical rules are mock/demo until reviewed. | MedGemma outputs strict JSON mapped only to curated `care_category` IDs + safety escalation flags (`red_flag_escalation`), never raw disease diagnoses or prescriptions. |
| **Untrusted Extraction Gate (PDF §2.3, §5.3)** | Unconfirmed PDF/OCR text must never automatically activate medication schedules. | All OCR & VLM outputs write to an immutable staging payload (`document_extraction`) with `pending_confirmation` status. Only explicit patient/doctor confirmation triggers `pr_confirm_prescription` or observation commits. |
| **RDBMS Lab Rubric (PDF §7)** | Must deliver 32+ 3NF tables, 3 functions, 3 transaction-controlled procedures, 4 triggers (`BEFORE`, `AFTER`, `STATEMENT NEW TABLE`), 12 SQL queries, 6 views, 4 DB roles with RLS, and 343,715 synthetic operational rows. | AI/OCR extensions plug directly into the 32-table 3NF PostgreSQL schema (`medical_document`, `intake_session`, `health_observation`, `prescription`, `audit_event`) without bypassing DB constraints, triggers, or RLS. |
| **Synthetic Data Only (PDF §1, §8.1; `AGENTS.md`)** | Zero real patient records in dev/demo/tests. | Use synthetic/de-identified mock prescriptions and synthetic lab PDFs for all tests, screenshots, and defense demos. |

---

## 3. Document Map

| Document | Purpose |
| :--- | :--- |
| [ARCHITECTURE.md](./ARCHITECTURE.md) | End-to-end system topology, mobile-first PWA design, decoupled AI/worker flows, security, and safety boundaries. |
| [AI_RESEARCH_AND_STACK.md](./AI_RESEARCH_AND_STACK.md) | Deep technical evaluation & concrete stack decisions for MedGemma (2 E4B / 1.5 4B / 26B-MoE), Voice ASR (Silero VAD + faster-whisper / MedASR), and 3-tier Prescription/Lab OCR. |
| [DATABASE_AND_RDBMS_EVOLUTION.md](./DATABASE_AND_RDBMS_EVOLUTION.md) | How v0.1's 17 tables scale to the 32-table 3NF baseline plus AI/OCR/voice extensions while honoring every RDBMS rubric item (`DB-01`–`DB-18`). |
| [DOCKER_AND_SCALABILITY.md](./DOCKER_AND_SCALABILITY.md) | Industry-standard Docker strategy (multi-stage builds, Compose profiles), lightweight runtime footprint, and horizontal scaling architecture. |
| [IMPLEMENTATION_ROADMAP.md](./IMPLEMENTATION_ROADMAP.md) | Phased execution plan (v0.1 → v1.0), 5-member team task split, mobile UX priorities, testing strategy, and formal Change-Control log template. |
| [PC1_SETUP_GUIDE.md](./PC1_SETUP_GUIDE.md) | Step-by-step setup for PC 1 (`RTX 2060 Super 8 GB`): drivers, Tailscale HTTPS, downloading/serving MedGemma, Postgres/FastAPI/React startup, and troubleshooting. |
| [PC2_SETUP_GUIDE.md](./PC2_SETUP_GUIDE.md) | Step-by-step setup for PC 2 (`RTX 4050 6 GB`): CUDA 12/cuDNN 9 Docker setup, pre-downloading `faster-whisper` + `PaddleOCR`, wiring to PC 1, and health checks. |
