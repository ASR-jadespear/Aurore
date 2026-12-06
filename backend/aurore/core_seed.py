from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from functools import lru_cache
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from . import core_models as cm
from .auth import hash_password

DEMO_PASSWORD = "AuroreDemo2026!"

# Deterministic synthetic UUIDs for reproducible seeding & tests
USER_ALEX_ID = UUID("10000000-0000-4000-8000-000000000001")
USER_NABILA_ID = UUID("10000000-0000-4000-8000-000000000002")
USER_DR_MINA_ID = UUID("10000000-0000-4000-8000-000000000101")
USER_DR_MAYA_ID = UUID("10000000-0000-4000-8000-000000000102")
USER_DR_SAMI_ID = UUID("10000000-0000-4000-8000-000000000103")
USER_ADMIN_ID = UUID("10000000-0000-4000-8000-000000000901")

PATIENT_ALEX_ID = UUID("20000000-0000-4000-8000-000000000001")
PATIENT_NABILA_ID = UUID("20000000-0000-4000-8000-000000000002")

DOCTOR_MINA_ID = UUID("30000000-0000-4000-8000-000000000101")
DOCTOR_MAYA_ID = UUID("30000000-0000-4000-8000-000000000102")
DOCTOR_SAMI_ID = UUID("30000000-0000-4000-8000-000000000103")

FACILITY_CEDARWELL_ID = UUID("40000000-0000-4000-8000-000000000001")
FACILITY_CLEARFIELD_ID = UUID("40000000-0000-4000-8000-000000000002")
FACILITY_NORTHBANK_ID = UUID("40000000-0000-4000-8000-000000000003")

SLOT_MINA_1_ID = UUID("50000000-0000-4000-8000-000000000001")
SLOT_MINA_2_ID = UUID("50000000-0000-4000-8000-000000000002")
SLOT_MAYA_1_ID = UUID("50000000-0000-4000-8000-000000000003")
SLOT_MAYA_2_ID = UUID("50000000-0000-4000-8000-000000000004")
SLOT_SAMI_1_ID = UUID("50000000-0000-4000-8000-000000000005")

SEED_CONSULTATION_ID = UUID("60000000-0000-4000-8000-000000000001")
SEED_PRESCRIPTION_ID = UUID("70000000-0000-4000-8000-000000000001")
SEED_RX_ITEM_ID = UUID("71000000-0000-4000-8000-000000000001")
SEED_SCHEDULE_ID = UUID("72000000-0000-4000-8000-000000000001")
SEED_DOSE_1_ID = UUID("73000000-0000-4000-8000-000000000001")
SEED_DOSE_2_ID = UUID("73000000-0000-4000-8000-000000000002")
SEED_DOCUMENT_ID = UUID("74000000-0000-4000-8000-000000000001")
SEED_FOLLOW_UP_ID = UUID("75000000-0000-4000-8000-000000000001")
SEED_GRANT_ID = UUID("76000000-0000-4000-8000-000000000001")
SEED_OBS_1_ID = UUID("77000000-0000-4000-8000-000000000001")
SEED_OBS_2_ID = UUID("77000000-0000-4000-8000-000000000002")
SEED_INTAKE_SESSION_ID = UUID("78000000-0000-4000-8000-000000000001")
SEED_INTAKE_ANSWER_ID = UUID("79000000-0000-4000-8000-000000000001")
SEED_REFERRAL_RESULT_ID = UUID("7a000000-0000-4000-8000-000000000001")


@lru_cache(maxsize=1)
def _demo_hash() -> str:
    return hash_password(DEMO_PASSWORD)


def _upsert_nothing(db: Session, model, rows: list[dict]) -> None:
    if rows:
        db.execute(insert(model).values(rows).on_conflict_do_nothing())


def seed_core(db: Session, as_of: date) -> None:
    """Seed the 32-table 3NF PostgreSQL baseline idempotently with synthetic data."""
    pwd_hash = _demo_hash()
    base_dt = datetime.combine(as_of, time(9, 0), tzinfo=UTC)

    # 1. Identity
    _upsert_nothing(db, cm.UserAccount, [
        {"user_id": USER_ALEX_ID, "email": "alex@aurore.local", "password_hash": pwd_hash, "role_code": "patient", "status": "active", "created_at": base_dt},
        {"user_id": USER_NABILA_ID, "email": "nabila@aurore.local", "password_hash": pwd_hash, "role_code": "patient", "status": "active", "created_at": base_dt},
        {"user_id": USER_DR_MINA_ID, "email": "mina@aurore.local", "password_hash": pwd_hash, "role_code": "doctor", "status": "active", "created_at": base_dt},
        {"user_id": USER_DR_MAYA_ID, "email": "maya@aurore.local", "password_hash": pwd_hash, "role_code": "doctor", "status": "active", "created_at": base_dt},
        {"user_id": USER_DR_SAMI_ID, "email": "sami@aurore.local", "password_hash": pwd_hash, "role_code": "doctor", "status": "active", "created_at": base_dt},
        {"user_id": USER_ADMIN_ID, "email": "admin@aurore.local", "password_hash": pwd_hash, "role_code": "admin", "status": "active", "created_at": base_dt},
    ])

    _upsert_nothing(db, cm.PatientProfile, [
        {"patient_id": PATIENT_ALEX_ID, "user_id": USER_ALEX_ID, "full_name": "Alex Taylor", "birth_year": 1996, "preferred_language": "en", "district": "Dhaka"},
        {"patient_id": PATIENT_NABILA_ID, "user_id": USER_NABILA_ID, "full_name": "Nabila Rahman", "birth_year": 1994, "preferred_language": "bn", "district": "Gazipur"},
    ])

    _upsert_nothing(db, cm.DoctorProfile, [
        {"doctor_id": DOCTOR_MINA_ID, "user_id": USER_DR_MINA_ID, "full_name": "Dr. Mina Rayhan", "initials": "MR", "registration_no": "SYN-BMDC-1001", "verified": True},
        {"doctor_id": DOCTOR_MAYA_ID, "user_id": USER_DR_MAYA_ID, "full_name": "Dr. Maya Rahat", "initials": "MR", "registration_no": "SYN-BMDC-1002", "verified": True},
        {"doctor_id": DOCTOR_SAMI_ID, "user_id": USER_DR_SAMI_ID, "full_name": "Dr. Sami Noor", "initials": "SN", "registration_no": "SYN-BMDC-1003", "verified": False},
    ])

    # 2. Directory
    _upsert_nothing(db, cm.CoreSpecialty, [
        {"specialty_id": 1, "name": "General medicine"},
        {"specialty_id": 2, "name": "Dermatology"},
        {"specialty_id": 3, "name": "Ophthalmology"},
    ])

    _upsert_nothing(db, cm.CoreDoctorSpecialty, [
        {"doctor_id": DOCTOR_MINA_ID, "specialty_id": 1, "role": "primary"},
        {"doctor_id": DOCTOR_MAYA_ID, "specialty_id": 3, "role": "primary"},
        {"doctor_id": DOCTOR_MAYA_ID, "specialty_id": 1, "role": "additional"},
        {"doctor_id": DOCTOR_SAMI_ID, "specialty_id": 1, "role": "primary"},
    ])

    _upsert_nothing(db, cm.CoreFacility, [
        {"facility_id": FACILITY_CEDARWELL_ID, "name": "Cedarwell Family Clinic", "district": "Dhaka", "latitude": Decimal("23.780573"), "longitude": Decimal("90.415300"), "refreshed_at": base_dt},
        {"facility_id": FACILITY_CLEARFIELD_ID, "name": "Clearfield Eye Studio", "district": "Dhaka", "latitude": Decimal("23.792400"), "longitude": Decimal("90.407100"), "refreshed_at": base_dt},
        {"facility_id": FACILITY_NORTHBANK_ID, "name": "Northbank Health Studio", "district": "Narayanganj", "latitude": Decimal("23.623800"), "longitude": Decimal("90.500000"), "refreshed_at": base_dt},
    ])

    # 3. Scheduling (future slots relative to as_of)
    slot_rows = [
        {"slot_id": SLOT_MINA_1_ID, "doctor_id": DOCTOR_MINA_ID, "facility_id": FACILITY_CEDARWELL_ID, "starts_at": base_dt + timedelta(days=1, hours=1), "ends_at": base_dt + timedelta(days=1, hours=1, minutes=30), "slot_status": "available"},
        {"slot_id": SLOT_MINA_2_ID, "doctor_id": DOCTOR_MINA_ID, "facility_id": FACILITY_CEDARWELL_ID, "starts_at": base_dt + timedelta(days=2, hours=2), "ends_at": base_dt + timedelta(days=2, hours=2, minutes=30), "slot_status": "available"},
        {"slot_id": SLOT_MAYA_1_ID, "doctor_id": DOCTOR_MAYA_ID, "facility_id": FACILITY_CLEARFIELD_ID, "starts_at": base_dt + timedelta(days=1, hours=3), "ends_at": base_dt + timedelta(days=1, hours=3, minutes=30), "slot_status": "available"},
        {"slot_id": SLOT_MAYA_2_ID, "doctor_id": DOCTOR_MAYA_ID, "facility_id": FACILITY_CLEARFIELD_ID, "starts_at": base_dt + timedelta(days=5, hours=1), "ends_at": base_dt + timedelta(days=5, hours=1, minutes=30), "slot_status": "available"},
        {"slot_id": SLOT_SAMI_1_ID, "doctor_id": DOCTOR_SAMI_ID, "facility_id": FACILITY_NORTHBANK_ID, "starts_at": base_dt + timedelta(days=2, hours=4), "ends_at": base_dt + timedelta(days=2, hours=4, minutes=30), "slot_status": "available"},
    ]
    _upsert_nothing(db, cm.AvailabilitySlot, slot_rows)

    # 4. Knowledge Graph (11 tables)
    _upsert_nothing(db, cm.ComplaintCategory, [
        {"complaint_id": 1, "name_en": "Eye comfort & vision", "name_bn": "চোখের আরাম ও দৃষ্টি"},
        {"complaint_id": 2, "name_en": "Skin & routine care", "name_bn": "ত্বক ও সাধারণ যত্ন"},
        {"complaint_id": 3, "name_en": "General wellbeing", "name_bn": "সাধারণ স্বাস্থ্য"},
    ])
    _upsert_nothing(db, cm.Symptom, [
        {"symptom_id": 1, "label_en": "Blurry or strained vision", "label_bn": "ঝাপসা দেখা বা চোখে চাপ"},
        {"symptom_id": 2, "label_en": "Skin itching or rash", "label_bn": "ত্বকে চুলকানি বা র‍্যাশ"},
        {"symptom_id": 3, "label_en": "Fever or general malaise", "label_bn": "জ্বর বা শরীর খারাপ"},
    ])
    _upsert_nothing(db, cm.ConditionGroup, [
        {"group_id": 1, "internal_label": "Demo eye navigation group", "demo_only": True},
        {"group_id": 2, "internal_label": "Demo skin navigation group", "demo_only": True},
        {"group_id": 3, "internal_label": "Demo general consultation group", "demo_only": True},
    ])
    _upsert_nothing(db, cm.KnowledgeSource, [
        {"source_id": 1, "citation": "Aurore v0.1 Synthetic Mock Navigation Pathways (Academic Prototype)", "url": None, "license_note": "Synthetic non-clinical demo data", "reviewed_on": date(2026, 11, 19)},
    ])
    _upsert_nothing(db, cm.ConditionSymptom, [
        {"group_id": 1, "symptom_id": 1, "source_id": 1, "association": "mock_primary"},
        {"group_id": 2, "symptom_id": 2, "source_id": 1, "association": "mock_primary"},
        {"group_id": 3, "symptom_id": 3, "source_id": 1, "association": "mock_primary"},
    ])
    _upsert_nothing(db, cm.CareCategory, [
        {"category_id": 1, "display_name_en": "General consultation", "display_name_bn": "সাধারণ পরামর্শ", "kind": "general"},
        {"category_id": 2, "display_name_en": "Skin care", "display_name_bn": "ত্বক যত্ন", "kind": "specialty"},
        {"category_id": 3, "display_name_en": "Eye care", "display_name_bn": "চক্ষু যত্ন", "kind": "specialty"},
        {"category_id": 4, "display_name_en": "Urgent escalation", "display_name_bn": "জরুরি সহায়তা", "kind": "escalation"},
    ])
    _upsert_nothing(db, cm.CoreCategorySpecialty, [
        {"category_id": 1, "specialty_id": 1, "priority_rank": 0},
        {"category_id": 2, "specialty_id": 2, "priority_rank": 0},
        {"category_id": 3, "specialty_id": 3, "priority_rank": 0},
    ])
    _upsert_nothing(db, cm.CoreQuestion, [
        {"question_id": 1, "complaint_id": 3, "symptom_id": 3, "prompt_en": "What is the main focus for your visit?", "prompt_bn": "আপনার ভিজিটের মূল বিষয় কী?", "answer_type": "single_choice"},
    ])
    _upsert_nothing(db, cm.CoreQuestionOption, [
        {"option_id": 1, "question_id": 1, "option_code": "eye", "label_en": "Eye care", "label_bn": "চক্ষু যত্ন"},
        {"option_id": 2, "question_id": 1, "option_code": "skin", "label_en": "Skin care", "label_bn": "ত্বক যত্ন"},
        {"option_id": 3, "question_id": 1, "option_code": "general", "label_en": "General consultation", "label_bn": "সাধারণ পরামর্শ"},
    ])
    _upsert_nothing(db, cm.RuleSet, [
        {"rule_set_id": 1, "complaint_id": 3, "version_no": 1, "state": "mock", "approved_by": USER_ADMIN_ID, "approved_on": date(2026, 11, 19)},
    ])
    _upsert_nothing(db, cm.DecisionRule, [
        {"rule_id": 1, "rule_set_id": 1, "from_question_id": 1, "option_id": 1, "group_id": 1, "next_question_id": None, "outcome_category_id": 3, "explanation": "Mock eye care navigation rule."},
        {"rule_id": 2, "rule_set_id": 1, "from_question_id": 1, "option_id": 2, "group_id": 2, "next_question_id": None, "outcome_category_id": 2, "explanation": "Mock skin care navigation rule."},
        {"rule_id": 3, "rule_set_id": 1, "from_question_id": 1, "option_id": 3, "group_id": 3, "next_question_id": None, "outcome_category_id": 1, "explanation": "Mock general consultation navigation rule."},
    ])

    # 5. Navigation sample
    _upsert_nothing(db, cm.IntakeSession, [
        {"session_id": SEED_INTAKE_SESSION_ID, "patient_id": PATIENT_ALEX_ID, "rule_set_id": 1, "started_at": base_dt - timedelta(days=3), "completed_at": base_dt - timedelta(days=3, minutes=-5), "status": "completed", "intake_mode": "deterministic_rule"},
    ])
    _upsert_nothing(db, cm.SessionAnswer, [
        {"answer_id": SEED_INTAKE_ANSWER_ID, "session_id": SEED_INTAKE_SESSION_ID, "question_id": 1, "option_id": 3, "answered_at": base_dt - timedelta(days=3)},
    ])
    _upsert_nothing(db, cm.ReferralResult, [
        {"result_id": SEED_REFERRAL_RESULT_ID, "session_id": SEED_INTAKE_SESSION_ID, "category_id": 1, "explanation": "Mock general consultation pathway selected.", "status": "generated", "created_at": base_dt - timedelta(days=3)},
    ])

    # 6. Records & Governance sample (skip if consultation already seeded)
    if db.get(cm.Consultation, SEED_CONSULTATION_ID) is None:
        _upsert_nothing(db, cm.Consultation, [
            {"consultation_id": SEED_CONSULTATION_ID, "appointment_id": None, "patient_id": PATIENT_ALEX_ID, "doctor_id": DOCTOR_MINA_ID, "status": "finalized", "summary_note": "Synthetic baseline wellness check (demo only).", "created_at": base_dt - timedelta(days=2), "finalized_at": base_dt - timedelta(days=2, hours=-1)},
        ])
        _upsert_nothing(db, cm.MedicalDocument, [
            {"document_id": SEED_DOCUMENT_ID, "patient_id": PATIENT_ALEX_ID, "consultation_id": SEED_CONSULTATION_ID, "document_type": "lab_report", "storage_key": "synthetic/demo-alex-cbc-2026.pdf", "mime_type": "application/pdf", "sha256_hex": "0" * 64, "extraction_status": "confirmed", "uploaded_at": base_dt - timedelta(days=2)},
        ])
        _upsert_nothing(db, cm.Prescription, [
            {"prescription_id": SEED_PRESCRIPTION_ID, "consultation_id": SEED_CONSULTATION_ID, "patient_id": PATIENT_ALEX_ID, "prescribed_by": DOCTOR_MINA_ID, "status": "confirmed", "issued_at": base_dt - timedelta(days=2), "confirmed_at": base_dt - timedelta(days=2)},
        ])
        _upsert_nothing(db, cm.PrescriptionItem, [
            {"item_id": SEED_RX_ITEM_ID, "prescription_id": SEED_PRESCRIPTION_ID, "medicine_text": "Synthetic Vitamin D3 (Demo)", "dose_amount": Decimal("1000.00"), "dose_unit": "IU", "recurrence_code": "once_daily", "duration_days": 7, "instructions": "Synthetic demo reminder after breakfast", "item_status": "confirmed"},
        ])
        _upsert_nothing(db, cm.MedicationSchedule, [
            {"schedule_id": SEED_SCHEDULE_ID, "item_id": SEED_RX_ITEM_ID, "patient_id": PATIENT_ALEX_ID, "starts_on": as_of - timedelta(days=1), "ends_on": as_of + timedelta(days=5), "recurrence_code": "once_daily", "time_of_day": time(9, 0), "status": "active"},
        ])
        _upsert_nothing(db, cm.DoseEvent, [
            {"event_id": SEED_DOSE_1_ID, "schedule_id": SEED_SCHEDULE_ID, "due_at": base_dt - timedelta(days=1), "event_status": "taken", "taken_at": base_dt - timedelta(days=1)},
            {"event_id": SEED_DOSE_2_ID, "schedule_id": SEED_SCHEDULE_ID, "due_at": base_dt, "event_status": "planned", "taken_at": None},
        ])
        # Batch insert health observations so TR-03 statement trigger builds observation_daily_summary
        _upsert_nothing(db, cm.HealthObservation, [
            {"observation_id": SEED_OBS_1_ID, "patient_id": PATIENT_ALEX_ID, "observation_type": "Systolic BP (Synthetic)", "reading": Decimal("118.000"), "unit": "mmHg", "observed_at": base_dt - timedelta(days=2)},
            {"observation_id": SEED_OBS_2_ID, "patient_id": PATIENT_ALEX_ID, "observation_type": "Systolic BP (Synthetic)", "reading": Decimal("122.000"), "unit": "mmHg", "observed_at": base_dt - timedelta(days=2, hours=-4)},
        ])
        _upsert_nothing(db, cm.FollowUp, [
            {"follow_up_id": SEED_FOLLOW_UP_ID, "consultation_id": SEED_CONSULTATION_ID, "patient_id": PATIENT_ALEX_ID, "due_at": base_dt + timedelta(days=5), "status": "pending"},
        ])
        _upsert_nothing(db, cm.RecordAccessGrant, [
            {"grant_id": SEED_GRANT_ID, "patient_id": PATIENT_ALEX_ID, "doctor_id": DOCTOR_MINA_ID, "scope": "full_records", "granted_at": base_dt - timedelta(days=2), "valid_until": base_dt + timedelta(days=30), "revoked_at": None},
        ])
        db.flush()

    # Keep seeded Alex profile reachable if already present
    _ = db.scalar(select(cm.PatientProfile.patient_id).where(cm.PatientProfile.patient_id == PATIENT_ALEX_ID))
