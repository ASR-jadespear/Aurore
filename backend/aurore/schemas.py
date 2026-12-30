from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from pydantic.alias_generators import to_camel

Key = Annotated[str, StringConstraints(min_length=1, max_length=64, pattern=r"^[a-z0-9-]+$")]


class WireModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True, extra="forbid")


class StartAssessment(WireModel):
    patient_id: Key


class SubmitAnswer(WireModel):
    question_id: Key
    option_value: Key
    revision: Annotated[int, Field(strict=True, ge=0, le=2_147_483_647)]


class Option(WireModel):
    value: str
    label: str
    detail: str


class Question(WireModel):
    id: str
    title: str
    description: str
    options: list[Option]


class Answer(WireModel):
    question_id: str
    question: str
    value: str
    label: str


class Category(WireModel):
    id: str
    label: str
    specialty: str


class Rule(WireModel):
    id: str
    explanation: str


class Result(WireModel):
    kind: Literal["mock-navigation"] = "mock-navigation"
    category: Category
    concern: Answer | None
    relevant_answers: list[Answer]
    rule: Rule


class ActiveAssessment(WireModel):
    status: Literal["in-progress"] = "in-progress"
    id: UUID
    revision: int
    question: Question
    number: int
    selected: str | None
    answers: list[Answer]


class IntakeClarifyingAnswer(WireModel):
    question_id: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    question_label: Annotated[str, StringConstraints(min_length=1, max_length=240)]
    answer_value: Annotated[str, StringConstraints(min_length=1, max_length=160)]
    answer_label: Annotated[str, StringConstraints(min_length=1, max_length=240)]


class CategoryFitScore(WireModel):
    category_id: str
    label: str
    score: int
    rationale_en: str
    rationale_bn: str


class IntakeModifiers(WireModel):
    duration: str | None = None
    progression: str | None = None
    negated_symptoms: list[str] = Field(default_factory=list)
    context_tags: list[str] = Field(default_factory=list)


class IntakeReasoningDetails(WireModel):
    clinical_summary_en: str
    clinical_summary_bn: str
    urgency_rationale_en: str
    urgency_rationale_bn: str
    category_scores: list[CategoryFitScore] = Field(default_factory=list)
    modifiers: IntakeModifiers = Field(default_factory=IntakeModifiers)
    visit_prep_questions_en: list[str] = Field(default_factory=list)
    visit_prep_questions_bn: list[str] = Field(default_factory=list)
    watch_out_signs_en: list[str] = Field(default_factory=list)
    watch_out_signs_bn: list[str] = Field(default_factory=list)
    clarifying_round: int = 1


class IntakeTraceSummary(WireModel):
    trace_id: UUID
    input_channel: Literal["text", "voice_verified"]
    asr_model: str | None = None
    detected_language: str | None = None
    user_verified_transcript: str
    extracted_symptoms: list[str]
    llm_model: str | None = None
    prompt_version: str
    urgency_flag: Literal["routine", "prompt", "urgent_escalation"]
    red_flags_triggered: bool
    red_flags: list[str]
    uncertainty_level: Literal["low", "medium", "high"]
    fallback_used: bool
    fallback_reason: str | None = None
    explanation_en: str
    explanation_bn: str
    clarifying_answers: list[IntakeClarifyingAnswer] = Field(default_factory=list)
    reasoning: IntakeReasoningDetails | None = None


class CompletedAssessment(WireModel):
    status: Literal["completed"] = "completed"
    id: UUID
    started_at: datetime
    completed_at: datetime
    answers: list[Answer]
    result: Result
    intake_mode: Literal["deterministic_rule", "medgemma_assisted", "safety_escalation"] = "deterministic_rule"
    input_channel: Literal["form", "text", "voice_verified"] = "form"
    intake_trace: IntakeTraceSummary | None = None


class Doctor(WireModel):
    id: str
    name: str
    initials: str
    facility_id: str


class Specialty(WireModel):
    id: str
    name: str


class Facility(WireModel):
    id: str
    name: str
    district: str


class DoctorSpecialty(WireModel):
    doctor_id: str
    specialty_id: str
    role: Literal["primary", "additional"]


class Slot(WireModel):
    id: str
    doctor_id: str
    starts_at: datetime
    status: Literal["available"]


class Directory(WireModel):
    doctors: list[Doctor]
    specialties: list[Specialty]
    facilities: list[Facility]
    doctor_specialties: list[DoctorSpecialty]
    permitted_specialty_ids: list[str]
    slots: list[Slot] = Field(default_factory=list)


class FacilityDirectoryEntry(WireModel):
    facility_id: UUID
    name: str
    facility_type: Literal["hospital", "clinic", "diagnostic_center", "pharmacy", "ambulance", "other"]
    division: str
    district: str
    area_name: str
    address: str
    phone: str | None
    email: str | None
    website: str | None
    operational_status: Literal["open", "limited", "closed", "unknown"]
    status_note: str | None
    status_updated_at: datetime
    is_demo: bool
    confirm_before_travel: Literal[True]
    services: list[str]
    services_bn: list[str]


class LibrarySource(WireModel):
    title: str
    publisher: str | None
    url: str | None


class LibraryArticle(WireModel):
    slug: str
    article_version_id: UUID
    published_at: datetime
    language: Literal["en", "bn"]
    title: str
    body: str
    sources: list[LibrarySource]


class AiStatus(WireModel):
    medgemma_configured: bool
    medgemma_model: str | None = None
    medgemma_circuit_open: bool
    asr_configured: bool
    asr_circuit_open: bool
    deterministic_fallback_ready: Literal[True] = True


class AiProbeResponse(WireModel):
    medgemma_reachable: bool
    medgemma_detail: str
    asr_reachable: bool
    asr_detail: str
    checked_at: datetime


class VoiceTranscribeResponse(WireModel):
    transcript: str
    detected_language: str
    language_probability: float | None = None
    duration_ms: int
    asr_model: str


class ClarifyingQuestionOption(WireModel):
    value: str
    label_en: str
    label_bn: str


class ClarifyingQuestion(WireModel):
    id: str
    prompt_en: str
    prompt_bn: str
    options: list[ClarifyingQuestionOption]


class SymptomIntakeRequest(WireModel):
    patient_id: Key
    transcript: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=2000)]
    input_channel: Literal["text", "voice_verified"] = "text"
    asr_model: Annotated[str | None, StringConstraints(max_length=120)] = None
    detected_language: Annotated[str | None, StringConstraints(max_length=16)] = None
    clarifying_answers: list[IntakeClarifyingAnswer] = Field(default_factory=list, max_length=10)
    finalize: bool = False


class ClarifyingIntakeResponse(WireModel):
    status: Literal["needs-clarification"] = "needs-clarification"
    detected_language: str
    extracted_symptoms: list[str]
    urgency_flag: Literal["routine", "prompt", "urgent_escalation"]
    red_flags_triggered: bool = False
    red_flags: list[str] = Field(default_factory=list)
    uncertainty_level: Literal["low", "medium", "high"]
    preliminary_category: Category | None = None
    clarifying_questions: list[ClarifyingQuestion]
    explanation_en: str
    explanation_bn: str
    llm_model: str | None = None
    fallback_used: bool
    fallback_reason: str | None = None
    reasoning: IntakeReasoningDetails | None = None


class CompletedIntakeResponse(WireModel):
    status: Literal["completed"] = "completed"
    assessment: CompletedAssessment


class BookAppointmentRequest(WireModel):
    patient_id: Key
    doctor_id: Key
    slot_id: Key
    session_id: UUID | None = None
    notes: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=280)] = None


class AppointmentSlotView(WireModel):
    id: str
    doctor_id: str
    starts_at: datetime
    status: Literal["available", "unavailable"]


class AppointmentView(WireModel):
    id: UUID
    patient_id: str
    status: Literal["confirmed", "cancelled"]
    doctor: Doctor
    facility: Facility
    slot: AppointmentSlotView
    session_id: UUID | None = None
    notes: str | None = None
    booked_at: datetime
    cancelled_at: datetime | None = None
