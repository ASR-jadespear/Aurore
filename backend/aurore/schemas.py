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


class CompletedAssessment(WireModel):
    status: Literal["completed"] = "completed"
    id: UUID
    started_at: datetime
    completed_at: datetime
    answers: list[Answer]
    result: Result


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
