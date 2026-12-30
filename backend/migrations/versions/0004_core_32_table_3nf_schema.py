"""core 32-table 3nf schema and observation daily summary

Revision ID: 0004
Revises: 0003
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")

    # ── 1. Identity (3 tables) ───────────────────────────────────────────────
    op.create_table(
        "user_account",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=180), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role_code", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("role_code IN ('patient', 'doctor', 'admin')", name="ck_user_account_role_code"),
        sa.CheckConstraint("status IN ('active', 'suspended')", name="ck_user_account_status"),
        sa.PrimaryKeyConstraint("user_id", name="pk_user_account"),
        sa.UniqueConstraint("email", name="uq_user_account_email"),
    )

    op.create_table(
        "patient_profile",
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("birth_year", sa.Integer(), nullable=True),
        sa.Column("preferred_language", sa.String(length=8), nullable=False, server_default="en"),
        sa.Column("district", sa.String(length=80), nullable=True),
        sa.CheckConstraint("birth_year IS NULL OR (birth_year BETWEEN 1900 AND 2026)", name="ck_patient_profile_birth_year"),
        sa.CheckConstraint("preferred_language IN ('en', 'bn')", name="ck_patient_profile_lang"),
        sa.ForeignKeyConstraint(["user_id"], ["user_account.user_id"], name="fk_patient_profile_user_id", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("patient_id", name="pk_patient_profile"),
        sa.UniqueConstraint("user_id", name="uq_patient_profile_user_id"),
    )

    op.create_table(
        "doctor_profile",
        sa.Column("doctor_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("initials", sa.String(length=8), nullable=False),
        sa.Column("registration_no", sa.String(length=64), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.ForeignKeyConstraint(["user_id"], ["user_account.user_id"], name="fk_doctor_profile_user_id", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("doctor_id", name="pk_doctor_profile"),
        sa.UniqueConstraint("user_id", name="uq_doctor_profile_user_id"),
        sa.UniqueConstraint("registration_no", name="uq_doctor_profile_registration_no"),
    )

    # ── 2. Directory (3 tables) ──────────────────────────────────────────────
    op.create_table(
        "specialty",
        sa.Column("specialty_id", sa.SmallInteger(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.PrimaryKeyConstraint("specialty_id", name="pk_specialty"),
        sa.UniqueConstraint("name", name="uq_specialty_name"),
    )

    op.create_table(
        "doctor_specialty",
        sa.Column("doctor_id", sa.Uuid(), nullable=False),
        sa.Column("specialty_id", sa.SmallInteger(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False, server_default="primary"),
        sa.CheckConstraint("role IN ('primary', 'additional')", name="ck_doctor_specialty_role"),
        sa.ForeignKeyConstraint(["doctor_id"], ["doctor_profile.doctor_id"], name="fk_doctor_specialty_doctor_id", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["specialty_id"], ["specialty.specialty_id"], name="fk_doctor_specialty_specialty_id"),
        sa.PrimaryKeyConstraint("doctor_id", "specialty_id", name="pk_doctor_specialty"),
    )
    op.create_index("ix_doctor_specialty_specialty_id", "doctor_specialty", ["specialty_id"], unique=False)
    op.create_index(
        "uq_doctor_specialty_primary",
        "doctor_specialty",
        ["doctor_id"],
        unique=True,
        postgresql_where=sa.text("role = 'primary'"),
    )

    op.create_table(
        "facility",
        sa.Column("facility_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("district", sa.String(length=80), nullable=False),
        sa.Column("latitude", sa.Numeric(precision=9, scale=6), nullable=True),
        sa.Column("longitude", sa.Numeric(precision=9, scale=6), nullable=True),
        sa.Column("refreshed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("facility_id", name="pk_facility"),
        sa.UniqueConstraint("district", "name", name="uq_facility_district_name"),
    )
    op.create_index("ix_facility_district", "facility", ["district"], unique=False)

    # ── 3. Scheduling (2 tables) ─────────────────────────────────────────────
    op.create_table(
        "availability_slot",
        sa.Column("slot_id", sa.Uuid(), nullable=False),
        sa.Column("doctor_id", sa.Uuid(), nullable=False),
        sa.Column("facility_id", sa.Uuid(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("slot_status", sa.String(length=16), nullable=False, server_default="available"),
        sa.CheckConstraint("ends_at > starts_at", name="ck_availability_slot_window"),
        sa.CheckConstraint("slot_status IN ('available', 'unavailable')", name="ck_availability_slot_status"),
        sa.ForeignKeyConstraint(["doctor_id"], ["doctor_profile.doctor_id"], name="fk_availability_slot_doctor_id", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["facility_id"], ["facility.facility_id"], name="fk_availability_slot_facility_id"),
        sa.PrimaryKeyConstraint("slot_id", name="pk_availability_slot"),
    )
    op.create_index("ix_availability_slot_doctor_starts", "availability_slot", ["doctor_id", "starts_at"], unique=False)
    op.execute(
        "ALTER TABLE availability_slot ADD CONSTRAINT ex_availability_slot_no_overlap "
        "EXCLUDE USING gist (doctor_id WITH =, tstzrange(starts_at, ends_at) WITH &&) "
        "WHERE (slot_status = 'available')"
    )

    op.create_table(
        "appointment",
        sa.Column("appointment_id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("slot_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="confirmed"),
        sa.Column("booked_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('confirmed', 'cancelled', 'completed')", name="ck_appointment_status"),
        sa.CheckConstraint(
            "(status IN ('confirmed', 'completed') AND cancelled_at IS NULL) OR "
            "(status = 'cancelled' AND cancelled_at IS NOT NULL)",
            name="ck_appointment_cancellation",
        ),
        sa.ForeignKeyConstraint(["patient_id"], ["patient_profile.patient_id"], name="fk_appointment_patient_id"),
        sa.ForeignKeyConstraint(["slot_id"], ["availability_slot.slot_id"], name="fk_appointment_slot_id"),
        sa.PrimaryKeyConstraint("appointment_id", name="pk_appointment"),
    )
    op.create_index("ix_appointment_patient_booked", "appointment", ["patient_id", "booked_at"], unique=False)
    op.create_index(
        "uq_appointment_confirmed_slot",
        "appointment",
        ["slot_id"],
        unique=True,
        postgresql_where=sa.text("status = 'confirmed'"),
    )

    # ── 4. Knowledge (11 tables) ─────────────────────────────────────────────
    op.create_table(
        "complaint_category",
        sa.Column("complaint_id", sa.SmallInteger(), nullable=False),
        sa.Column("name_en", sa.String(length=120), nullable=False),
        sa.Column("name_bn", sa.String(length=120), nullable=True),
        sa.PrimaryKeyConstraint("complaint_id", name="pk_complaint_category"),
        sa.UniqueConstraint("name_en", name="uq_complaint_category_name_en"),
    )

    op.create_table(
        "symptom",
        sa.Column("symptom_id", sa.Integer(), nullable=False),
        sa.Column("label_en", sa.String(length=160), nullable=False),
        sa.Column("label_bn", sa.String(length=160), nullable=True),
        sa.PrimaryKeyConstraint("symptom_id", name="pk_symptom"),
        sa.UniqueConstraint("label_en", name="uq_symptom_label_en"),
    )

    op.create_table(
        "condition_group",
        sa.Column("group_id", sa.Integer(), nullable=False),
        sa.Column("internal_label", sa.String(length=160), nullable=False),
        sa.Column("demo_only", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.PrimaryKeyConstraint("group_id", name="pk_condition_group"),
        sa.UniqueConstraint("internal_label", name="uq_condition_group_internal_label"),
    )

    op.create_table(
        "knowledge_source",
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("citation", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("license_note", sa.Text(), nullable=True),
        sa.Column("reviewed_on", sa.Date(), nullable=True),
        sa.PrimaryKeyConstraint("source_id", name="pk_knowledge_source"),
    )

    op.create_table(
        "condition_symptom",
        sa.Column("group_id", sa.Integer(), nullable=False),
        sa.Column("symptom_id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("association", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(["group_id"], ["condition_group.group_id"], name="fk_condition_symptom_group_id"),
        sa.ForeignKeyConstraint(["symptom_id"], ["symptom.symptom_id"], name="fk_condition_symptom_symptom_id"),
        sa.ForeignKeyConstraint(["source_id"], ["knowledge_source.source_id"], name="fk_condition_symptom_source_id"),
        sa.PrimaryKeyConstraint("group_id", "symptom_id", name="pk_condition_symptom"),
    )

    op.create_table(
        "care_category",
        sa.Column("category_id", sa.SmallInteger(), nullable=False),
        sa.Column("display_name_en", sa.String(length=120), nullable=False),
        sa.Column("display_name_bn", sa.String(length=120), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False, server_default="specialty"),
        sa.CheckConstraint("kind IN ('general', 'specialty', 'escalation')", name="ck_care_category_kind"),
        sa.PrimaryKeyConstraint("category_id", name="pk_care_category"),
    )

    op.create_table(
        "category_specialty",
        sa.Column("category_id", sa.SmallInteger(), nullable=False),
        sa.Column("specialty_id", sa.SmallInteger(), nullable=False),
        sa.Column("priority_rank", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.CheckConstraint("priority_rank >= 0", name="ck_category_specialty_rank"),
        sa.ForeignKeyConstraint(["category_id"], ["care_category.category_id"], name="fk_category_specialty_category_id"),
        sa.ForeignKeyConstraint(["specialty_id"], ["specialty.specialty_id"], name="fk_category_specialty_specialty_id"),
        sa.PrimaryKeyConstraint("category_id", "specialty_id", name="pk_category_specialty"),
    )

    op.create_table(
        "question",
        sa.Column("question_id", sa.Integer(), nullable=False),
        sa.Column("complaint_id", sa.SmallInteger(), nullable=False),
        sa.Column("symptom_id", sa.Integer(), nullable=True),
        sa.Column("prompt_en", sa.Text(), nullable=False),
        sa.Column("prompt_bn", sa.Text(), nullable=True),
        sa.Column("answer_type", sa.String(length=24), nullable=False, server_default="single_choice"),
        sa.CheckConstraint("answer_type IN ('single_choice', 'boolean')", name="ck_question_answer_type"),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaint_category.complaint_id"], name="fk_question_complaint_id"),
        sa.ForeignKeyConstraint(["symptom_id"], ["symptom.symptom_id"], name="fk_question_symptom_id"),
        sa.PrimaryKeyConstraint("question_id", name="pk_question"),
    )

    op.create_table(
        "question_option",
        sa.Column("option_id", sa.Integer(), nullable=False),
        sa.Column("question_id", sa.Integer(), nullable=False),
        sa.Column("option_code", sa.String(length=64), nullable=False),
        sa.Column("label_en", sa.String(length=160), nullable=False),
        sa.Column("label_bn", sa.String(length=160), nullable=True),
        sa.ForeignKeyConstraint(["question_id"], ["question.question_id"], name="fk_question_option_question_id", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("option_id", name="pk_question_option"),
        sa.UniqueConstraint("question_id", "option_code", name="uq_question_option_code"),
    )

    op.create_table(
        "rule_set",
        sa.Column("rule_set_id", sa.Integer(), nullable=False),
        sa.Column("complaint_id", sa.SmallInteger(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False, server_default="draft"),
        sa.Column("approved_by", sa.Uuid(), nullable=True),
        sa.Column("approved_on", sa.Date(), nullable=True),
        sa.CheckConstraint("version_no >= 1", name="ck_rule_set_version"),
        sa.CheckConstraint("state IN ('draft', 'approved', 'mock', 'retired')", name="ck_rule_set_state"),
        sa.ForeignKeyConstraint(["approved_by"], ["user_account.user_id"], name="fk_rule_set_approved_by"),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaint_category.complaint_id"], name="fk_rule_set_complaint_id"),
        sa.PrimaryKeyConstraint("rule_set_id", name="pk_rule_set"),
        sa.UniqueConstraint("complaint_id", "version_no", name="uq_rule_set_complaint_version"),
    )

    op.create_table(
        "decision_rule",
        sa.Column("rule_id", sa.Integer(), nullable=False),
        sa.Column("rule_set_id", sa.Integer(), nullable=False),
        sa.Column("from_question_id", sa.Integer(), nullable=False),
        sa.Column("option_id", sa.Integer(), nullable=False),
        sa.Column("group_id", sa.Integer(), nullable=True),
        sa.Column("next_question_id", sa.Integer(), nullable=True),
        sa.Column("outcome_category_id", sa.SmallInteger(), nullable=True),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.CheckConstraint("(next_question_id IS NULL) <> (outcome_category_id IS NULL)", name="ck_decision_rule_one_target"),
        sa.CheckConstraint("next_question_id IS NULL OR next_question_id <> from_question_id", name="ck_decision_rule_no_self_loop"),
        sa.ForeignKeyConstraint(["from_question_id"], ["question.question_id"], name="fk_decision_rule_from_question_id"),
        sa.ForeignKeyConstraint(["group_id"], ["condition_group.group_id"], name="fk_decision_rule_group_id"),
        sa.ForeignKeyConstraint(["next_question_id"], ["question.question_id"], name="fk_decision_rule_next_question_id"),
        sa.ForeignKeyConstraint(["option_id"], ["question_option.option_id"], name="fk_decision_rule_option_id"),
        sa.ForeignKeyConstraint(["outcome_category_id"], ["care_category.category_id"], name="fk_decision_rule_outcome_category_id"),
        sa.ForeignKeyConstraint(["rule_set_id"], ["rule_set.rule_set_id"], name="fk_decision_rule_rule_set_id", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("rule_id", name="pk_decision_rule"),
        sa.UniqueConstraint("rule_set_id", "from_question_id", "option_id", name="uq_decision_rule_edge"),
    )

    # ── 5. Navigation (3 tables) ─────────────────────────────────────────────
    op.create_table(
        "intake_session",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("rule_set_id", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="in_progress"),
        sa.Column("intake_mode", sa.String(length=32), nullable=False, server_default="deterministic_rule"),
        sa.CheckConstraint("status IN ('in_progress', 'completed', 'abandoned')", name="ck_intake_session_status"),
        sa.CheckConstraint("intake_mode IN ('deterministic_rule', 'medgemma_assisted', 'safety_escalation')", name="ck_intake_session_mode"),
        sa.ForeignKeyConstraint(["patient_id"], ["patient_profile.patient_id"], name="fk_intake_session_patient_id"),
        sa.ForeignKeyConstraint(["rule_set_id"], ["rule_set.rule_set_id"], name="fk_intake_session_rule_set_id"),
        sa.PrimaryKeyConstraint("session_id", name="pk_intake_session"),
    )
    op.create_index("ix_intake_session_patient_started", "intake_session", ["patient_id", "started_at"], unique=False)

    op.create_table(
        "session_answer",
        sa.Column("answer_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Integer(), nullable=False),
        sa.Column("option_id", sa.Integer(), nullable=False),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["option_id"], ["question_option.option_id"], name="fk_session_answer_option_id"),
        sa.ForeignKeyConstraint(["question_id"], ["question.question_id"], name="fk_session_answer_question_id"),
        sa.ForeignKeyConstraint(["session_id"], ["intake_session.session_id"], name="fk_session_answer_session_id", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("answer_id", name="pk_session_answer"),
        sa.UniqueConstraint("session_id", "question_id", name="uq_session_answer_session_question"),
    )

    op.create_table(
        "referral_result",
        sa.Column("result_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.SmallInteger(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="generated"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("status IN ('generated', 'escalated', 'booked')", name="ck_referral_result_status"),
        sa.ForeignKeyConstraint(["category_id"], ["care_category.category_id"], name="fk_referral_result_category_id"),
        sa.ForeignKeyConstraint(["session_id"], ["intake_session.session_id"], name="fk_referral_result_session_id", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("result_id", name="pk_referral_result"),
        sa.UniqueConstraint("session_id", name="uq_referral_result_session_id"),
    )

    # ── 6. Records (8 core tables + observation_daily_summary for TR-03) ─────
    op.create_table(
        "consultation",
        sa.Column("consultation_id", sa.Uuid(), nullable=False),
        sa.Column("appointment_id", sa.Uuid(), nullable=True),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("doctor_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="open"),
        sa.Column("summary_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("finalized_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('open', 'finalized', 'cancelled')", name="ck_consultation_status"),
        sa.ForeignKeyConstraint(["appointment_id"], ["appointment.appointment_id"], name="fk_consultation_appointment_id"),
        sa.ForeignKeyConstraint(["doctor_id"], ["doctor_profile.doctor_id"], name="fk_consultation_doctor_id"),
        sa.ForeignKeyConstraint(["patient_id"], ["patient_profile.patient_id"], name="fk_consultation_patient_id"),
        sa.PrimaryKeyConstraint("consultation_id", name="pk_consultation"),
        sa.UniqueConstraint("appointment_id", name="uq_consultation_appointment_id"),
    )
    op.create_index("ix_consultation_patient_created", "consultation", ["patient_id", "created_at"], unique=False)
    op.create_index("ix_consultation_doctor_created", "consultation", ["doctor_id", "created_at"], unique=False)

    op.create_table(
        "medical_document",
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("consultation_id", sa.Uuid(), nullable=True),
        sa.Column("document_type", sa.String(length=32), nullable=False, server_default="other"),
        sa.Column("storage_key", sa.Text(), nullable=False),
        sa.Column("mime_type", sa.String(length=120), nullable=False),
        sa.Column("sha256_hex", sa.String(length=64), nullable=True),
        sa.Column("extraction_status", sa.String(length=32), nullable=False, server_default="uploaded"),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "document_type IN ('prescription', 'lab_report', 'imaging_report', 'discharge_summary', 'other')",
            name="ck_medical_document_type",
        ),
        sa.CheckConstraint(
            "extraction_status IN ('uploaded', 'queued', 'processing', 'pending_confirmation', 'confirmed', 'rejected', 'failed')",
            name="ck_medical_document_status",
        ),
        sa.ForeignKeyConstraint(["consultation_id"], ["consultation.consultation_id"], name="fk_medical_document_consultation_id"),
        sa.ForeignKeyConstraint(["patient_id"], ["patient_profile.patient_id"], name="fk_medical_document_patient_id"),
        sa.PrimaryKeyConstraint("document_id", name="pk_medical_document"),
    )
    op.create_index("ix_medical_document_patient_uploaded", "medical_document", ["patient_id", "uploaded_at"], unique=False)

    op.create_table(
        "prescription",
        sa.Column("prescription_id", sa.Uuid(), nullable=False),
        sa.Column("consultation_id", sa.Uuid(), nullable=True),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("prescribed_by", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="draft"),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('draft', 'pending_confirmation', 'confirmed', 'cancelled')", name="ck_prescription_status"),
        sa.ForeignKeyConstraint(["consultation_id"], ["consultation.consultation_id"], name="fk_prescription_consultation_id"),
        sa.ForeignKeyConstraint(["patient_id"], ["patient_profile.patient_id"], name="fk_prescription_patient_id"),
        sa.ForeignKeyConstraint(["prescribed_by"], ["doctor_profile.doctor_id"], name="fk_prescription_prescribed_by"),
        sa.PrimaryKeyConstraint("prescription_id", name="pk_prescription"),
    )
    op.create_index("ix_prescription_patient_issued", "prescription", ["patient_id", "issued_at"], unique=False)

    op.create_table(
        "prescription_item",
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("prescription_id", sa.Uuid(), nullable=False),
        sa.Column("medicine_text", sa.String(length=200), nullable=False),
        sa.Column("dose_amount", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("dose_unit", sa.String(length=32), nullable=True),
        sa.Column("recurrence_code", sa.String(length=24), nullable=False, server_default="daily"),
        sa.Column("duration_days", sa.Integer(), nullable=False, server_default="7"),
        sa.Column("instructions", sa.Text(), nullable=True),
        sa.Column("item_status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.CheckConstraint("dose_amount IS NULL OR dose_amount > 0", name="ck_prescription_item_dose_positive"),
        sa.CheckConstraint("duration_days >= 1 AND duration_days <= 365", name="ck_prescription_item_duration"),
        sa.CheckConstraint("recurrence_code IN ('once_daily', 'twice_daily', 'thrice_daily', 'daily', 'weekdays_only', 'as_needed')", name="ck_prescription_item_recurrence"),
        sa.CheckConstraint("item_status IN ('pending', 'confirmed', 'discontinued')", name="ck_prescription_item_status"),
        sa.ForeignKeyConstraint(["prescription_id"], ["prescription.prescription_id"], name="fk_prescription_item_prescription_id", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("item_id", name="pk_prescription_item"),
    )
    op.create_index("ix_prescription_item_prescription", "prescription_item", ["prescription_id"], unique=False)

    op.create_table(
        "medication_schedule",
        sa.Column("schedule_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=True),
        sa.Column("recurrence_code", sa.String(length=24), nullable=False),
        sa.Column("time_of_day", sa.Time(), nullable=False, server_default="09:00:00"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.CheckConstraint("ends_on IS NULL OR ends_on >= starts_on", name="ck_medication_schedule_dates"),
        sa.CheckConstraint("recurrence_code IN ('once_daily', 'twice_daily', 'thrice_daily', 'daily', 'weekdays_only', 'as_needed')", name="ck_medication_schedule_recurrence"),
        sa.CheckConstraint("status IN ('active', 'paused', 'completed', 'cancelled')", name="ck_medication_schedule_status"),
        sa.ForeignKeyConstraint(["item_id"], ["prescription_item.item_id"], name="fk_medication_schedule_item_id", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["patient_id"], ["patient_profile.patient_id"], name="fk_medication_schedule_patient_id"),
        sa.PrimaryKeyConstraint("schedule_id", name="pk_medication_schedule"),
    )
    op.create_index("ix_medication_schedule_patient_status", "medication_schedule", ["patient_id", "status"], unique=False)

    op.create_table(
        "dose_event",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("schedule_id", sa.Uuid(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("event_status", sa.String(length=16), nullable=False, server_default="planned"),
        sa.Column("taken_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("event_status IN ('planned', 'taken', 'skipped', 'missed')", name="ck_dose_event_status"),
        sa.CheckConstraint(
            "(event_status = 'taken' AND taken_at IS NOT NULL) OR (event_status <> 'taken' AND taken_at IS NULL)",
            name="ck_dose_event_taken_at",
        ),
        sa.ForeignKeyConstraint(["schedule_id"], ["medication_schedule.schedule_id"], name="fk_dose_event_schedule_id", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("event_id", name="pk_dose_event"),
        sa.UniqueConstraint("schedule_id", "due_at", name="uq_dose_event_schedule_due_at"),
    )
    op.create_index("ix_dose_event_due_status", "dose_event", ["due_at", "event_status"], unique=False)

    op.create_table(
        "health_observation",
        sa.Column("observation_id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("observation_type", sa.String(length=80), nullable=False),
        sa.Column("reading", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column("unit", sa.String(length=32), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["patient_id"], ["patient_profile.patient_id"], name="fk_health_observation_patient_id"),
        sa.PrimaryKeyConstraint("observation_id", name="pk_health_observation"),
    )
    op.create_index("ix_health_observation_patient_observed", "health_observation", ["patient_id", "observed_at"], unique=False)

    op.create_table(
        "observation_daily_summary",
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("observation_type", sa.String(length=80), nullable=False),
        sa.Column("unit", sa.String(length=32), nullable=False),
        sa.Column("summary_date", sa.Date(), nullable=False),
        sa.Column("reading_count", sa.Integer(), nullable=False),
        sa.Column("sum_reading", sa.Numeric(precision=16, scale=3), nullable=False),
        sa.Column("min_reading", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column("max_reading", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column("avg_reading", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.CheckConstraint("reading_count >= 1", name="ck_observation_daily_summary_count"),
        sa.ForeignKeyConstraint(["patient_id"], ["patient_profile.patient_id"], name="fk_observation_daily_summary_patient_id", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("patient_id", "observation_type", "unit", "summary_date", name="pk_observation_daily_summary"),
    )

    op.create_table(
        "follow_up",
        sa.Column("follow_up_id", sa.Uuid(), nullable=False),
        sa.Column("consultation_id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.CheckConstraint("status IN ('pending', 'completed', 'cancelled')", name="ck_follow_up_status"),
        sa.ForeignKeyConstraint(["consultation_id"], ["consultation.consultation_id"], name="fk_follow_up_consultation_id", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["patient_id"], ["patient_profile.patient_id"], name="fk_follow_up_patient_id"),
        sa.PrimaryKeyConstraint("follow_up_id", name="pk_follow_up"),
    )
    op.create_index("ix_follow_up_patient_due", "follow_up", ["patient_id", "due_at"], unique=False)

    # ── 7. Governance (2 tables) ─────────────────────────────────────────────
    op.create_table(
        "record_access_grant",
        sa.Column("grant_id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("patient_user_id", sa.Uuid(), nullable=True),
        sa.Column("doctor_id", sa.Uuid(), nullable=False),
        sa.Column("scope", sa.String(length=32), nullable=False, server_default="full_records"),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("scope IN ('full_records', 'prescriptions_only', 'observations_only')", name="ck_record_access_grant_scope"),
        sa.CheckConstraint("valid_until IS NULL OR valid_until >= granted_at", name="ck_record_access_grant_validity"),
        sa.ForeignKeyConstraint(["doctor_id"], ["doctor_profile.doctor_id"], name="fk_record_access_grant_doctor_id"),
        sa.ForeignKeyConstraint(["patient_id"], ["patient_profile.patient_id"], name="fk_record_access_grant_patient_id"),
        sa.ForeignKeyConstraint(["patient_user_id"], ["user_account.user_id"], name="fk_record_access_grant_patient_user_id"),
        sa.PrimaryKeyConstraint("grant_id", name="pk_record_access_grant"),
    )
    op.create_index("ix_record_access_grant_doctor_patient", "record_access_grant", ["doctor_id", "patient_id"], unique=False)

    op.create_table(
        "audit_event",
        sa.Column("audit_id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("entity_type", sa.String(length=48), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=48), nullable=False),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["actor_user_id"], ["user_account.user_id"], name="fk_audit_event_actor_user_id"),
        sa.PrimaryKeyConstraint("audit_id", name="pk_audit_event"),
    )
    op.create_index("ix_audit_event_entity", "audit_event", ["entity_type", "entity_id", "changed_at"], unique=False)


def downgrade():
    op.drop_index("ix_audit_event_entity", table_name="audit_event")
    op.drop_table("audit_event")
    op.drop_index("ix_record_access_grant_doctor_patient", table_name="record_access_grant")
    op.drop_table("record_access_grant")
    op.drop_index("ix_follow_up_patient_due", table_name="follow_up")
    op.drop_table("follow_up")
    op.drop_table("observation_daily_summary")
    op.drop_index("ix_health_observation_patient_observed", table_name="health_observation")
    op.drop_table("health_observation")
    op.drop_index("ix_dose_event_due_status", table_name="dose_event")
    op.drop_table("dose_event")
    op.drop_index("ix_medication_schedule_patient_status", table_name="medication_schedule")
    op.drop_table("medication_schedule")
    op.drop_index("ix_prescription_item_prescription", table_name="prescription_item")
    op.drop_table("prescription_item")
    op.drop_index("ix_prescription_patient_issued", table_name="prescription")
    op.drop_table("prescription")
    op.drop_index("ix_medical_document_patient_uploaded", table_name="medical_document")
    op.drop_table("medical_document")
    op.drop_index("ix_consultation_doctor_created", table_name="consultation")
    op.drop_index("ix_consultation_patient_created", table_name="consultation")
    op.drop_table("consultation")
    op.drop_table("referral_result")
    op.drop_table("session_answer")
    op.drop_index("ix_intake_session_patient_started", table_name="intake_session")
    op.drop_table("intake_session")
    op.drop_table("decision_rule")
    op.drop_table("rule_set")
    op.drop_table("question_option")
    op.drop_table("question")
    op.drop_table("category_specialty")
    op.drop_table("care_category")
    op.drop_table("condition_symptom")
    op.drop_table("knowledge_source")
    op.drop_table("condition_group")
    op.drop_table("symptom")
    op.drop_table("complaint_category")
    op.drop_index("uq_appointment_confirmed_slot", table_name="appointment", postgresql_where=sa.text("status = 'confirmed'"))
    op.drop_index("ix_appointment_patient_booked", table_name="appointment")
    op.drop_table("appointment")
    op.execute("ALTER TABLE availability_slot DROP CONSTRAINT IF EXISTS ex_availability_slot_no_overlap")
    op.drop_index("ix_availability_slot_doctor_starts", table_name="availability_slot")
    op.drop_table("availability_slot")
    op.drop_index("ix_facility_district", table_name="facility")
    op.drop_table("facility")
    op.drop_index("uq_doctor_specialty_primary", table_name="doctor_specialty", postgresql_where=sa.text("role = 'primary'"))
    op.drop_index("ix_doctor_specialty_specialty_id", table_name="doctor_specialty")
    op.drop_table("doctor_specialty")
    op.drop_table("specialty")
    op.drop_table("doctor_profile")
    op.drop_table("patient_profile")
    op.drop_table("user_account")
