from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import assessments, models as m, schemas as s


def _appointment_view(db: Session, appointment: m.Appointment) -> s.AppointmentView:
    doctor = db.get(m.Doctor, appointment.doctor_id)
    facility = db.get(m.Facility, doctor.facility_id)
    slot = db.get(m.AvailableSlot, appointment.slot_id)
    return s.AppointmentView(
        id=appointment.id,
        patient_id=appointment.patient_id,
        status=appointment.status,
        doctor=s.Doctor.model_validate(doctor),
        facility=s.Facility.model_validate(facility),
        slot=s.AppointmentSlotView(
            id=slot.id,
            doctor_id=slot.doctor_id,
            starts_at=slot.starts_at.astimezone(UTC),
            status=slot.status,
        ),
        session_id=appointment.session_id,
        notes=appointment.notes,
        booked_at=appointment.booked_at.astimezone(UTC),
        cancelled_at=appointment.cancelled_at.astimezone(UTC) if appointment.cancelled_at else None,
    )


def reserve_appointment(
    db: Session,
    body: s.BookAppointmentRequest,
    *,
    now: datetime | None = None,
) -> s.AppointmentView:
    """Atomically reserve an available doctor slot, preventing concurrent double-booking."""
    assessments.require_demo_patient(db, body.patient_id)
    timestamp = now or datetime.now(UTC)

    # Lock the slot row FOR UPDATE to serialize concurrent reservation attempts.
    slot = db.scalar(
        select(m.AvailableSlot)
        .where(m.AvailableSlot.id == body.slot_id)
        .with_for_update()
    )
    if slot is None:
        raise HTTPException(404, "Slot not found")
    if slot.doctor_id != body.doctor_id:
        raise HTTPException(422, "Slot does not belong to the selected doctor")
    if slot.status != "available":
        raise HTTPException(409, "This slot is not available for booking")
    if slot.starts_at.astimezone(UTC) <= timestamp:
        raise HTTPException(409, "This slot has already passed. Choose a future time.")

    if body.session_id is not None:
        linked = db.get(m.AssessmentSession, body.session_id)
        if linked is None or linked.patient_id != body.patient_id:
            raise HTTPException(404, "Referenced assessment session not found")

    existing = db.scalar(
        select(m.Appointment.id).where(
            m.Appointment.slot_id == slot.id,
            m.Appointment.status == "confirmed",
        )
    )
    if existing is not None:
        raise HTTPException(409, "This slot has already been booked. Please choose another time.")

    appointment = m.Appointment(
        id=uuid4(),
        patient_id=body.patient_id,
        doctor_id=body.doctor_id,
        slot_id=body.slot_id,
        session_id=body.session_id,
        status="confirmed",
        notes=body.notes,
        booked_at=timestamp,
        cancelled_at=None,
    )
    db.add(appointment)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "This slot was just reserved by another request. Please choose another time.") from exc

    return _appointment_view(db, appointment)


def list_appointments(db: Session, patient_id: str) -> list[s.AppointmentView]:
    assessments.require_demo_patient(db, patient_id)
    rows = db.scalars(
        select(m.Appointment)
        .where(m.Appointment.patient_id == patient_id)
        .order_by(m.Appointment.booked_at.desc(), m.Appointment.id)
    ).all()
    return [_appointment_view(db, row) for row in rows]


def cancel_appointment(
    db: Session,
    appointment_id: UUID,
    *,
    now: datetime | None = None,
) -> s.AppointmentView:
    appointment = db.scalar(
        select(m.Appointment)
        .where(
            m.Appointment.id == appointment_id,
            m.Appointment.patient_id == assessments.DEMO_PATIENT_ID,
        )
        .with_for_update()
    )
    if appointment is None:
        raise HTTPException(404, "Appointment not found")
    if appointment.status == "cancelled":
        raise HTTPException(409, "Appointment is already cancelled")

    timestamp = now or datetime.now(UTC)
    appointment.status = "cancelled"
    appointment.cancelled_at = max(timestamp, appointment.booked_at.astimezone(UTC))
    db.flush()
    return _appointment_view(db, appointment)
