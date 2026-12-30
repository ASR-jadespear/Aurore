from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from .schemas import WireModel


class AuthRegisterRequest(WireModel):
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=180)]
    password: Annotated[str, StringConstraints(min_length=8, max_length=128)]
    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
    preferred_language: Literal["en", "bn"] = "en"
    district: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=80)] = "Dhaka"


class AuthLoginRequest(WireModel):
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=180)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class AuthUserView(WireModel):
    user_id: UUID
    email: str
    role: Literal["patient", "doctor", "admin"]
    full_name: str
    patient_id: UUID | None = None
    doctor_id: UUID | None = None
    verified: bool | None = None
    preferred_language: Literal["en", "bn"] = "en"


class AuthTokenResponse(WireModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: AuthUserView


class CoreDoctorMatch(WireModel):
    doctor_id: UUID
    full_name: str
    initials: str
    verified: bool
    specialty_name: str
    specialty_role: str
    facility_id: UUID
    facility_name: str
    district: str
    match_score: Decimal
    open_slots: list[dict]


class DueMedicationItem(WireModel):
    schedule_id: UUID
    event_id: UUID
    medicine_text: str
    dose_amount: Decimal | None = None
    dose_unit: str | None = None
    recurrence_code: str
    due_at: datetime
    event_status: Literal["planned", "taken", "skipped", "missed"]
    taken_at: datetime | None = None


class ObservationInput(WireModel):
    observation_type: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    reading: Decimal = Field(gt=0, lt=100000)
    unit: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
    observed_at: datetime | None = None


class BatchObservationsRequest(WireModel):
    observations: list[ObservationInput] = Field(min_length=1, max_length=1000)


class ObservationView(WireModel):
    observation_id: UUID
    observation_type: str
    reading: Decimal
    unit: str
    observed_at: datetime


class ObservationDailySummaryView(WireModel):
    observation_type: str
    unit: str
    summary_date: date
    reading_count: int
    min_reading: Decimal
    max_reading: Decimal
    avg_reading: Decimal


class AccessGrantView(WireModel):
    grant_id: UUID
    patient_id: UUID
    doctor_id: UUID
    doctor_name: str
    scope: str
    granted_at: datetime
    valid_until: datetime | None = None
    revoked_at: datetime | None = None


class CreateAccessGrantRequest(WireModel):
    doctor_id: UUID
    scope: Literal["full_records", "prescriptions_only", "observations_only"] = "full_records"
    valid_days: Annotated[int, Field(ge=1, le=365)] = 30


class ReserveCoreSlotRequest(WireModel):
    slot_id: UUID


class LogDoseRequest(WireModel):
    status: Literal["taken", "skipped"]


class PatientTimelineResponse(WireModel):
    patient_id: UUID
    full_name: str
    adherence_pct: Decimal | None = None
    consultations: list[dict]
    appointments: list[dict]
    due_medications: list[DueMedicationItem]
    observations: list[ObservationView]
    daily_summaries: list[ObservationDailySummaryView]
    follow_ups: list[dict]
    grants: list[AccessGrantView]


class CreateConsultationRequest(WireModel):
    patient_id: UUID
    appointment_id: UUID | None = None
    summary_note: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=1000)] = None


class PrescriptionItemInput(WireModel):
    medicine_text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
    dose_amount: Decimal | None = Field(default=None, gt=0)
    dose_unit: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=32)] = None
    recurrence_code: Literal["once_daily", "twice_daily", "thrice_daily", "daily", "weekdays_only", "as_needed"] = "once_daily"
    duration_days: Annotated[int, Field(ge=1, le=365)] = 7
    instructions: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=400)] = None


class CreatePrescriptionRequest(WireModel):
    patient_id: UUID
    consultation_id: UUID | None = None
    items: list[PrescriptionItemInput] = Field(min_length=1, max_length=20)


class VerifyDoctorRequest(WireModel):
    verified: bool


class AnalyticsResponse(WireModel):
    q06_doctor_district_ranking: list[dict]
    q07_q08_monthly_trends: list[dict]
    q09_adherence_by_schedule: list[dict]
    q10_facility_specialty_rollup: list[dict]
    q11_observation_weekly_stats: list[dict]
    q12_intake_outcome_distribution: list[dict]
