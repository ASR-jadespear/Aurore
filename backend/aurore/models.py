from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, MetaData,
    String, UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "pk": "pk_%(table_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "ix": "ix_%(table_name)s_%(column_0_name)s",
    })


class Patient(Base):
    __tablename__ = "demo_patients"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))


class Specialty(Base):
    __tablename__ = "specialties"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)


class Category(Base):
    __tablename__ = "consultation_categories"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    label: Mapped[str] = mapped_column(String(120), unique=True)


class CategorySpecialty(Base):
    __tablename__ = "category_specialties"
    __table_args__ = (
        UniqueConstraint("category_id", "position"),
        CheckConstraint("position >= 0", name="position_nonnegative"),
    )
    category_id: Mapped[str] = mapped_column(ForeignKey("consultation_categories.id"), primary_key=True)
    specialty_id: Mapped[str] = mapped_column(ForeignKey("specialties.id"), primary_key=True)
    position: Mapped[int]


class Question(Base):
    __tablename__ = "questions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(250))
    description: Mapped[str]


class QuestionOption(Base):
    __tablename__ = "question_options"
    __table_args__ = (
        UniqueConstraint("question_id", "position"),
        CheckConstraint("position >= 0", name="position_nonnegative"),
    )
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id"), primary_key=True)
    value: Mapped[str] = mapped_column(String(64), primary_key=True)
    label: Mapped[str] = mapped_column(String(160))
    detail: Mapped[str]
    position: Mapped[int]


class ConsultationRule(Base):
    __tablename__ = "consultation_rules"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    category_id: Mapped[str] = mapped_column(ForeignKey("consultation_categories.id"))
    explanation: Mapped[str]


class RuleOption(Base):
    __tablename__ = "rule_options"
    __table_args__ = (
        ForeignKeyConstraint(["question_id", "option_value"], ["question_options.question_id", "question_options.value"]),
    )
    rule_id: Mapped[str] = mapped_column(ForeignKey("consultation_rules.id"), primary_key=True)
    question_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    option_value: Mapped[str] = mapped_column(String(64), primary_key=True)


class RuleEvidence(Base):
    __tablename__ = "rule_evidence"
    rule_id: Mapped[str] = mapped_column(ForeignKey("consultation_rules.id"), primary_key=True)
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id"), primary_key=True)


class Questionnaire(Base):
    __tablename__ = "questionnaires"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    first_question_id: Mapped[str] = mapped_column(ForeignKey("questions.id"))
    concern_question_id: Mapped[str] = mapped_column(ForeignKey("questions.id"))
    fallback_rule_id: Mapped[str] = mapped_column(ForeignKey("consultation_rules.id"))


class QuestionTransition(Base):
    __tablename__ = "question_transitions"
    __table_args__ = (
        ForeignKeyConstraint(["question_id", "option_value"], ["question_options.question_id", "question_options.value"]),
        CheckConstraint("(next_question_id IS NULL) <> (rule_id IS NULL)", name="one_target"),
        CheckConstraint("next_question_id <> question_id", name="no_self_loop"),
    )
    question_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    option_value: Mapped[str] = mapped_column(String(64), primary_key=True)
    next_question_id: Mapped[str | None] = mapped_column(ForeignKey("questions.id"))
    rule_id: Mapped[str | None] = mapped_column(ForeignKey("consultation_rules.id"))


class AssessmentSession(Base):
    __tablename__ = "assessment_sessions"
    __table_args__ = (
        CheckConstraint("revision >= 0", name="revision_nonnegative"),
        CheckConstraint(
            "(completed_at IS NULL AND result_rule_id IS NULL AND current_question_id IS NOT NULL) OR "
            "(completed_at IS NOT NULL AND result_rule_id IS NOT NULL AND current_question_id IS NULL)",
            name="completion_state",
        ),
        CheckConstraint("completed_at >= started_at", name="chronology"),
        Index("ix_assessment_sessions_patient_history", "patient_id", "completed_at"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("demo_patients.id"))
    questionnaire_id: Mapped[str] = mapped_column(ForeignKey("questionnaires.id"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    current_question_id: Mapped[str | None] = mapped_column(ForeignKey("questions.id"))
    result_rule_id: Mapped[str | None] = mapped_column(ForeignKey("consultation_rules.id"))
    revision: Mapped[int] = mapped_column(default=0)


class AssessmentAnswer(Base):
    __tablename__ = "assessment_answers"
    __table_args__ = (
        ForeignKeyConstraint(["question_id", "option_value"], ["question_options.question_id", "question_options.value"]),
        UniqueConstraint("session_id", "question_id"),
        CheckConstraint("position >= 0", name="position_nonnegative"),
    )
    session_id: Mapped[UUID] = mapped_column(ForeignKey("assessment_sessions.id", ondelete="CASCADE"), primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[str] = mapped_column(String(64))
    option_value: Mapped[str] = mapped_column(String(64))


class Facility(Base):
    __tablename__ = "facilities"
    __table_args__ = (UniqueConstraint("district", "name"),)
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    district: Mapped[str] = mapped_column(String(80), index=True)


class Doctor(Base):
    __tablename__ = "doctors"
    __table_args__ = (UniqueConstraint("facility_id", "name"),)
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    initials: Mapped[str] = mapped_column(String(8))
    facility_id: Mapped[str] = mapped_column(ForeignKey("facilities.id"))


class DoctorSpecialty(Base):
    __tablename__ = "doctor_specialties"
    __table_args__ = (
        CheckConstraint("role IN ('primary', 'additional')", name="known_role"),
        Index("ix_doctor_specialties_specialty_id", "specialty_id"),
    )
    doctor_id: Mapped[str] = mapped_column(ForeignKey("doctors.id"), primary_key=True)
    specialty_id: Mapped[str] = mapped_column(ForeignKey("specialties.id"), primary_key=True)
    role: Mapped[str] = mapped_column(String(16))


Index("uq_doctor_primary_specialty", DoctorSpecialty.doctor_id, unique=True,
      postgresql_where=DoctorSpecialty.role == "primary")


class AvailableSlot(Base):
    __tablename__ = "available_slots"
    __table_args__ = (
        UniqueConstraint("doctor_id", "starts_at"),
        CheckConstraint("status IN ('available', 'unavailable')", name="known_status"),
    )
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    doctor_id: Mapped[str] = mapped_column(ForeignKey("doctors.id"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16))
