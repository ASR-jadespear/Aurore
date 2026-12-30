# Clinical Safety & Emergency Triage Protocols

Project Aurore is a non-diagnostic care navigation academic prototype. Its safety architecture separates **deterministic clinical safety rules** from **optional generative inference (MedGemma / ASR)** and follows patient-facing digital triage principles (WHO ETAT/IMCI danger signs, NHS Pathways red-flag gating, Bangladesh emergency & crisis response lines, and HAI-DEF non-diagnostic usage bounds).

---

## 1. Protocol Compliance Matrix

| Protocol Requirement | Implementation | Enforcement Status |
| :--- | :--- | :--- |
| **Upfront Emergency & Crisis Notice** | [AssessmentPage](file:///home/adi/Downloads/Aurore/frontend/src/pages/assessment-page.tsx) displays a persistent `role="note"` banner before both Voice/Text Intake and Guided Questionnaire modes (`999` + Kaan Pete Roi `09612-119911`). | Enforced |
| **Pre-LLM Deterministic Red-Flag Short-Circuit** | [`analyze_symptoms`](file:///home/adi/Downloads/Aurore/backend/aurore/intake.py) calls [`detect_red_flags`](file:///home/adi/Downloads/Aurore/backend/aurore/safety.py) *before* contacting MedGemma. Emergency triggers return immediate `urgent_escalation` without LLM latency. | Enforced |
| **Single + Compound Red-Flag Protocols** | Covers chest pain/pressure, respiratory distress, stroke/seizure/confusion/thunderclap headache, severe bleeding/hematemesis/melena, sudden vision loss/eye chemical trauma, airway/facial anaphylaxis, inability to keep fluids down, plus compound **meningitis/sepsis**, **dengue hemorrhagic**, **obstetric**, **pediatric infant**, and **acute glaucoma** warning patterns (EN / বাংলা / Banglish + `pg_trgm`). | Enforced |
| **Dedicated Mental Health Crisis Protocol** | `self_harm_crisis` triggers supportive crisis guidance with **999** + **Kaan Pete Roi (`09612-119911`)** rather than somatic chest-pain ER templates, both server-side and in [SymptomIntakePanel](file:///home/adi/Downloads/Aurore/frontend/src/components/assessment/symptom-intake-panel.tsx). | Enforced |
| **Bilingual Negation Guardrails** | [`split_affirmative_and_negated`](file:///home/adi/Downloads/Aurore/backend/aurore/safety.py) separates `"no"`, `"don't have"`, `"without"`, `"nei"`, `"নেই"`, etc., into verified negative findings without suppressing `"cannot breathe"` or `"not just chest pain"`. | Enforced |
| **Post-LLM Grounding & Anti-Prescribing Sanitizer** | [`validate_and_ground_navigation`](file:///home/adi/Downloads/Aurore/backend/aurore/safety.py) + [`sanitize_llm_text`](file:///home/adi/Downloads/Aurore/backend/aurore/safety.py) reject hallucinated categories (`ungrounded_category_fallback`), downgrade high-uncertainty specialist guesses (`high_uncertainty_gp_escalation`), override missed red flags, and replace LLM prose containing drug dosages (`mg`/`ml`/drug names) or definitive diagnostic claims (`llm_safety_sanitized`). | Enforced |
| **Transcript Verification Gate** | Voice recordings transcribe via `worker/asr` into `"Verify & edit transcript"` before symptom analysis runs (`SW-11`). | Enforced |
| **PII Redaction & Provenance Audit** | [`redact_pii`](file:///home/adi/Downloads/Aurore/backend/aurore/inference.py) masks email addresses, phone numbers, and numeric IDs prior to outbound LLM calls; `ai_intake_traces` logs model, prompt version, fallback reasons, and structured `reasoning_json`. | Enforced |
| **No Invented Providers or Unsafe Schedules** | Doctors, verified credentials, and slots come strictly from PostgreSQL (`consultation_categories` / `doctor_profile`) with atomic `FOR UPDATE` + partial unique confirmed-slot constraints. | Enforced |
