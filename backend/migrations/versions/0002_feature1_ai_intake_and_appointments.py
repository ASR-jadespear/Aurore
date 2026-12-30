"""feature 1 ai intake traces and atomic appointments

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "assessment_sessions",
        sa.Column("intake_mode", sa.String(length=32), nullable=False, server_default="deterministic_rule"),
    )
    op.add_column(
        "assessment_sessions",
        sa.Column("input_channel", sa.String(length=32), nullable=False, server_default="form"),
    )
    op.create_check_constraint(
        "ck_assessment_sessions_known_intake_mode",
        "assessment_sessions",
        "intake_mode IN ('deterministic_rule', 'medgemma_assisted', 'safety_escalation')",
    )
    op.create_check_constraint(
        "ck_assessment_sessions_known_input_channel",
        "assessment_sessions",
        "input_channel IN ('form', 'text', 'voice_verified')",
    )

    op.create_table(
        "ai_intake_traces",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=True),
        sa.Column("patient_id", sa.String(length=64), nullable=False),
        sa.Column("input_channel", sa.String(length=32), nullable=False),
        sa.Column("asr_model", sa.String(length=120), nullable=True),
        sa.Column("detected_language", sa.String(length=16), nullable=True),
        sa.Column("user_verified_transcript", sa.Text(), nullable=False),
        sa.Column("clarifying_qa_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("extracted_symptoms_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("llm_model", sa.String(length=120), nullable=True),
        sa.Column("prompt_version", sa.String(length=32), nullable=False),
        sa.Column("urgency_flag", sa.String(length=32), nullable=False),
        sa.Column("red_flags_triggered", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("red_flags_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("uncertainty_level", sa.String(length=16), nullable=False),
        sa.Column("mapped_category_id", sa.String(length=64), nullable=True),
        sa.Column("fallback_used", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("fallback_reason", sa.String(length=120), nullable=True),
        sa.Column("explanation_en", sa.Text(), nullable=False),
        sa.Column("explanation_bn", sa.Text(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("input_channel IN ('text', 'voice_verified')", name="ck_ai_intake_traces_known_input_channel"),
        sa.CheckConstraint("urgency_flag IN ('routine', 'prompt', 'urgent_escalation')", name="ck_ai_intake_traces_known_urgency_flag"),
        sa.CheckConstraint("uncertainty_level IN ('low', 'medium', 'high')", name="ck_ai_intake_traces_known_uncertainty_level"),
        sa.CheckConstraint("latency_ms >= 0", name="ck_ai_intake_traces_latency_nonnegative"),
        sa.ForeignKeyConstraint(["mapped_category_id"], ["consultation_categories.id"], name="fk_ai_intake_traces_mapped_category_id_consultation_categories"),
        sa.ForeignKeyConstraint(["patient_id"], ["demo_patients.id"], name="fk_ai_intake_traces_patient_id_demo_patients"),
        sa.ForeignKeyConstraint(["session_id"], ["assessment_sessions.id"], name="fk_ai_intake_traces_session_id_assessment_sessions", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_ai_intake_traces"),
    )
    op.create_index("ix_ai_intake_traces_session_id", "ai_intake_traces", ["session_id"], unique=False)
    op.create_index("ix_ai_intake_traces_patient_created", "ai_intake_traces", ["patient_id", "created_at"], unique=False)

    op.create_table(
        "appointments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.String(length=64), nullable=False),
        sa.Column("doctor_id", sa.String(length=64), nullable=False),
        sa.Column("slot_id", sa.String(length=64), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="confirmed"),
        sa.Column("notes", sa.String(length=280), nullable=True),
        sa.Column("booked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('confirmed', 'cancelled')", name="ck_appointments_known_status"),
        sa.CheckConstraint(
            "(status = 'confirmed' AND cancelled_at IS NULL) OR (status = 'cancelled' AND cancelled_at IS NOT NULL)",
            name="ck_appointments_cancellation_state",
        ),
        sa.CheckConstraint("cancelled_at IS NULL OR cancelled_at >= booked_at", name="ck_appointments_chronology"),
        sa.ForeignKeyConstraint(["doctor_id"], ["doctors.id"], name="fk_appointments_doctor_id_doctors"),
        sa.ForeignKeyConstraint(["patient_id"], ["demo_patients.id"], name="fk_appointments_patient_id_demo_patients"),
        sa.ForeignKeyConstraint(["session_id"], ["assessment_sessions.id"], name="fk_appointments_session_id_assessment_sessions", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["slot_id"], ["available_slots.id"], name="fk_appointments_slot_id_available_slots"),
        sa.PrimaryKeyConstraint("id", name="pk_appointments"),
    )
    op.create_index("ix_appointments_patient_booked", "appointments", ["patient_id", "booked_at"], unique=False)
    op.create_index("ix_appointments_doctor_id", "appointments", ["doctor_id"], unique=False)
    op.create_index(
        "uq_appointments_confirmed_slot",
        "appointments",
        ["slot_id"],
        unique=True,
        postgresql_where=sa.text("status = 'confirmed'"),
    )


def downgrade():
    op.drop_index("uq_appointments_confirmed_slot", table_name="appointments", postgresql_where=sa.text("status = 'confirmed'"))
    op.drop_index("ix_appointments_doctor_id", table_name="appointments")
    op.drop_index("ix_appointments_patient_booked", table_name="appointments")
    op.drop_table("appointments")

    op.drop_index("ix_ai_intake_traces_patient_created", table_name="ai_intake_traces")
    op.drop_index("ix_ai_intake_traces_session_id", table_name="ai_intake_traces")
    op.drop_table("ai_intake_traces")

    op.drop_constraint("ck_assessment_sessions_known_input_channel", "assessment_sessions", type_="check")
    op.drop_constraint("ck_assessment_sessions_known_intake_mode", "assessment_sessions", type_="check")
    op.drop_column("assessment_sessions", "input_channel")
    op.drop_column("assessment_sessions", "intake_mode")
