from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    Time,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base


class UserAccount(Base):
    __tablename__ = "user_account"
    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(180), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    role_code: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PatientProfile(Base):
    __tablename__ = "patient_profile"
    patient_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("user_account.user_id", ondelete="CASCADE"), unique=True)
    full_name: Mapped[str] = mapped_column(String(120))
    birth_year: Mapped[int | None] = mapped_column(Integer)
    preferred_language: Mapped[str] = mapped_column(String(8), default="en")
    district: Mapped[str | None] = mapped_column(String(80))


class DoctorProfile(Base):
    __tablename__ = "doctor_profile"
    doctor_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("user_account.user_id", ondelete="CASCADE"), unique=True)
    full_name: Mapped[str] = mapped_column(String(120))
    initials: Mapped[str] = mapped_column(String(8))
    registration_no: Mapped[str] = mapped_column(String(64), unique=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)


class CoreSpecialty(Base):
    __tablename__ = "specialty"
    specialty_id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)


class CoreDoctorSpecialty(Base):
    __tablename__ = "doctor_specialty"
    doctor_id: Mapped[UUID] = mapped_column(ForeignKey("doctor_profile.doctor_id", ondelete="CASCADE"), primary_key=True)
    specialty_id: Mapped[int] = mapped_column(ForeignKey("specialty.specialty_id"), primary_key=True)
    role: Mapped[str] = mapped_column(String(16), default="primary")


class CoreFacility(Base):
    __tablename__ = "facility"
    facility_id: Mapped[UUID] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    district: Mapped[str] = mapped_column(String(80))
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    refreshed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AvailabilitySlot(Base):
    __tablename__ = "availability_slot"
    slot_id: Mapped[UUID] = mapped_column(primary_key=True)
    doctor_id: Mapped[UUID] = mapped_column(ForeignKey("doctor_profile.doctor_id", ondelete="CASCADE"))
    facility_id: Mapped[UUID] = mapped_column(ForeignKey("facility.facility_id"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    slot_status: Mapped[str] = mapped_column(String(16), default="available")


class CoreAppointment(Base):
    __tablename__ = "appointment"
    appointment_id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patient_profile.patient_id"))
    slot_id: Mapped[UUID] = mapped_column(ForeignKey("availability_slot.slot_id"))
    status: Mapped[str] = mapped_column(String(16), default="confirmed")
    booked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ComplaintCategory(Base):
    __tablename__ = "complaint_category"
    complaint_id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    name_en: Mapped[str] = mapped_column(String(120), unique=True)
    name_bn: Mapped[str | None] = mapped_column(String(120))


class Symptom(Base):
    __tablename__ = "symptom"
    symptom_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    label_en: Mapped[str] = mapped_column(String(160), unique=True)
    label_bn: Mapped[str | None] = mapped_column(String(160))


class ConditionGroup(Base):
    __tablename__ = "condition_group"
    group_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    internal_label: Mapped[str] = mapped_column(String(160), unique=True)
    demo_only: Mapped[bool] = mapped_column(Boolean, default=True)


class KnowledgeSource(Base):
    __tablename__ = "knowledge_source"
    source_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    citation: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    license_note: Mapped[str | None] = mapped_column(Text)
    reviewed_on: Mapped[date | None] = mapped_column(Date)


class ConditionSymptom(Base):
    __tablename__ = "condition_symptom"
    group_id: Mapped[int] = mapped_column(ForeignKey("condition_group.group_id"), primary_key=True)
    symptom_id: Mapped[int] = mapped_column(ForeignKey("symptom.symptom_id"), primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("knowledge_source.source_id"))
    association: Mapped[str] = mapped_column(String(64))


class CareCategory(Base):
    __tablename__ = "care_category"
    category_id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    display_name_en: Mapped[str] = mapped_column(String(120))
    display_name_bn: Mapped[str | None] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(32), default="specialty")


class CoreCategorySpecialty(Base):
    __tablename__ = "category_specialty"
    category_id: Mapped[int] = mapped_column(ForeignKey("care_category.category_id"), primary_key=True)
    specialty_id: Mapped[int] = mapped_column(ForeignKey("specialty.specialty_id"), primary_key=True)
    priority_rank: Mapped[int] = mapped_column(SmallInteger, default=0)


class CoreQuestion(Base):
    __tablename__ = "question"
    question_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaint_category.complaint_id"))
    symptom_id: Mapped[int | None] = mapped_column(ForeignKey("symptom.symptom_id"))
    prompt_en: Mapped[str] = mapped_column(Text)
    prompt_bn: Mapped[str | None] = mapped_column(Text)
    answer_type: Mapped[str] = mapped_column(String(24), default="single_choice")


class CoreQuestionOption(Base):
    __tablename__ = "question_option"
    option_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("question.question_id", ondelete="CASCADE"))
    option_code: Mapped[str] = mapped_column(String(64))
    label_en: Mapped[str] = mapped_column(String(160))
    label_bn: Mapped[str | None] = mapped_column(String(160))


class RuleSet(Base):
    __tablename__ = "rule_set"
    rule_set_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaint_category.complaint_id"))
    version_no: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(16), default="draft")
    approved_by: Mapped[UUID | None] = mapped_column(ForeignKey("user_account.user_id"))
    approved_on: Mapped[date | None] = mapped_column(Date)


class DecisionRule(Base):
    __tablename__ = "decision_rule"
    rule_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rule_set_id: Mapped[int] = mapped_column(ForeignKey("rule_set.rule_set_id", ondelete="CASCADE"))
    from_question_id: Mapped[int] = mapped_column(ForeignKey("question.question_id"))
    option_id: Mapped[int] = mapped_column(ForeignKey("question_option.option_id"))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("condition_group.group_id"))
    next_question_id: Mapped[int | None] = mapped_column(ForeignKey("question.question_id"))
    outcome_category_id: Mapped[int | None] = mapped_column(ForeignKey("care_category.category_id"))
    explanation: Mapped[str | None] = mapped_column(Text)


class IntakeSession(Base):
    __tablename__ = "intake_session"
    session_id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patient_profile.patient_id"))
    rule_set_id: Mapped[int] = mapped_column(ForeignKey("rule_set.rule_set_id"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(24), default="in_progress")
    intake_mode: Mapped[str] = mapped_column(String(32), default="deterministic_rule")


class SessionAnswer(Base):
    __tablename__ = "session_answer"
    answer_id: Mapped[UUID] = mapped_column(primary_key=True)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("intake_session.session_id", ondelete="CASCADE"))
    question_id: Mapped[int] = mapped_column(ForeignKey("question.question_id"))
    option_id: Mapped[int] = mapped_column(ForeignKey("question_option.option_id"))
    answered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ReferralResult(Base):
    __tablename__ = "referral_result"
    result_id: Mapped[UUID] = mapped_column(primary_key=True)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("intake_session.session_id", ondelete="CASCADE"), unique=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("care_category.category_id"))
    explanation: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="generated")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Consultation(Base):
    __tablename__ = "consultation"
    consultation_id: Mapped[UUID] = mapped_column(primary_key=True)
    appointment_id: Mapped[UUID | None] = mapped_column(ForeignKey("appointment.appointment_id"), unique=True)
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patient_profile.patient_id"))
    doctor_id: Mapped[UUID] = mapped_column(ForeignKey("doctor_profile.doctor_id"))
    status: Mapped[str] = mapped_column(String(24), default="open")
    summary_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MedicalDocument(Base):
    __tablename__ = "medical_document"
    document_id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patient_profile.patient_id"))
    consultation_id: Mapped[UUID | None] = mapped_column(ForeignKey("consultation.consultation_id"))
    document_type: Mapped[str] = mapped_column(String(32), default="other")
    storage_key: Mapped[str] = mapped_column(Text)
    mime_type: Mapped[str] = mapped_column(String(120))
    sha256_hex: Mapped[str | None] = mapped_column(String(64))
    extraction_status: Mapped[str] = mapped_column(String(32), default="uploaded")
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Prescription(Base):
    __tablename__ = "prescription"
    prescription_id: Mapped[UUID] = mapped_column(primary_key=True)
    consultation_id: Mapped[UUID | None] = mapped_column(ForeignKey("consultation.consultation_id"))
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patient_profile.patient_id"))
    prescribed_by: Mapped[UUID | None] = mapped_column(ForeignKey("doctor_profile.doctor_id"))
    status: Mapped[str] = mapped_column(String(32), default="draft")
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PrescriptionItem(Base):
    __tablename__ = "prescription_item"
    item_id: Mapped[UUID] = mapped_column(primary_key=True)
    prescription_id: Mapped[UUID] = mapped_column(ForeignKey("prescription.prescription_id", ondelete="CASCADE"))
    medicine_text: Mapped[str] = mapped_column(String(200))
    dose_amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    dose_unit: Mapped[str | None] = mapped_column(String(32))
    recurrence_code: Mapped[str] = mapped_column(String(24), default="daily")
    duration_days: Mapped[int] = mapped_column(Integer, default=7)
    instructions: Mapped[str | None] = mapped_column(Text)
    item_status: Mapped[str] = mapped_column(String(24), default="pending")


class MedicationSchedule(Base):
    __tablename__ = "medication_schedule"
    schedule_id: Mapped[UUID] = mapped_column(primary_key=True)
    item_id: Mapped[UUID] = mapped_column(ForeignKey("prescription_item.item_id", ondelete="CASCADE"))
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patient_profile.patient_id"))
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)
    recurrence_code: Mapped[str] = mapped_column(String(24))
    time_of_day: Mapped[time] = mapped_column(Time)
    status: Mapped[str] = mapped_column(String(16), default="active")


class DoseEvent(Base):
    __tablename__ = "dose_event"
    event_id: Mapped[UUID] = mapped_column(primary_key=True)
    schedule_id: Mapped[UUID] = mapped_column(ForeignKey("medication_schedule.schedule_id", ondelete="CASCADE"))
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    event_status: Mapped[str] = mapped_column(String(16), default="planned")
    taken_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class HealthObservation(Base):
    __tablename__ = "health_observation"
    observation_id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patient_profile.patient_id"))
    observation_type: Mapped[str] = mapped_column(String(80))
    reading: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    unit: Mapped[str] = mapped_column(String(32))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ObservationDailySummary(Base):
    __tablename__ = "observation_daily_summary"
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patient_profile.patient_id", ondelete="CASCADE"), primary_key=True)
    observation_type: Mapped[str] = mapped_column(String(80), primary_key=True)
    unit: Mapped[str] = mapped_column(String(32), primary_key=True)
    summary_date: Mapped[date] = mapped_column(Date, primary_key=True)
    reading_count: Mapped[int] = mapped_column(Integer)
    sum_reading: Mapped[Decimal] = mapped_column(Numeric(16, 3))
    min_reading: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    max_reading: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    avg_reading: Mapped[Decimal] = mapped_column(Numeric(12, 3))


class FollowUp(Base):
    __tablename__ = "follow_up"
    follow_up_id: Mapped[UUID] = mapped_column(primary_key=True)
    consultation_id: Mapped[UUID] = mapped_column(ForeignKey("consultation.consultation_id", ondelete="CASCADE"))
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patient_profile.patient_id"))
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default="pending")


class RecordAccessGrant(Base):
    __tablename__ = "record_access_grant"
    grant_id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patient_profile.patient_id"))
    patient_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("user_account.user_id"))
    doctor_id: Mapped[UUID] = mapped_column(ForeignKey("doctor_profile.doctor_id"))
    scope: Mapped[str] = mapped_column(String(32), default="full_records")
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditEvent(Base):
    __tablename__ = "audit_event"
    audit_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    actor_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("user_account.user_id"))
    entity_type: Mapped[str] = mapped_column(String(48))
    entity_id: Mapped[UUID] = mapped_column(primary_key=True) if False else mapped_column()
    action: Mapped[str] = mapped_column(String(48))
    metadata_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
