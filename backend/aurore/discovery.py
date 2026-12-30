from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import models as m
from . import schemas as s


def slot_filter(now: datetime, within_days: int | None):
    has_confirmed_booking = select(m.Appointment.id).where(
        m.Appointment.slot_id == m.AvailableSlot.id,
        m.Appointment.status == "confirmed",
    ).exists()
    filters = [
        m.AvailableSlot.status == "available",
        m.AvailableSlot.starts_at > now,
        ~has_confirmed_booking,
    ]
    if within_days is not None:
        filters.append(m.AvailableSlot.starts_at <= now + timedelta(days=within_days))
    return filters


def doctor_directory(db: Session, category_id, specialty_id, district, search, within_days):
    specialties = db.scalars(select(m.Specialty).order_by(m.Specialty.name)).all()
    facilities = db.scalars(select(m.Facility).order_by(m.Facility.name)).all()
    permitted = [item.id for item in specialties] if category_id is None else list(db.scalars(
        select(m.CategorySpecialty.specialty_id).where(m.CategorySpecialty.category_id == category_id)
        .order_by(m.CategorySpecialty.position)
    ))
    wanted = [item for item in permitted if specialty_id is None or item == specialty_id]

    now = datetime.now(UTC)
    has_specialty = select(m.DoctorSpecialty.doctor_id).where(
        m.DoctorSpecialty.doctor_id == m.Doctor.id, m.DoctorSpecialty.specialty_id.in_(wanted),
    ).exists()
    active_slot_filters = slot_filter(now, within_days)
    has_slot = select(m.AvailableSlot.id).where(
        m.AvailableSlot.doctor_id == m.Doctor.id, *active_slot_filters,
    ).exists()
    query = select(m.Doctor).join(m.Facility).where(has_specialty, has_slot)
    if district:
        query = query.where(m.Facility.district == district)
    if search and (term := search.strip()):
        searchable_specialty = select(m.DoctorSpecialty.doctor_id).join(m.Specialty).where(
            m.DoctorSpecialty.doctor_id == m.Doctor.id, m.Specialty.name.icontains(term, autoescape=True),
        ).exists()
        query = query.where(or_(
            m.Doctor.name.icontains(term, autoescape=True), m.Facility.name.icontains(term, autoescape=True),
            m.Facility.district.icontains(term, autoescape=True), searchable_specialty,
        ))
    doctors = db.scalars(query.order_by(m.Doctor.name, m.Doctor.id)).all()
    doctor_ids = [doctor.id for doctor in doctors]
    links = db.scalars(select(m.DoctorSpecialty).where(
        m.DoctorSpecialty.doctor_id.in_(doctor_ids),
    ).order_by(m.DoctorSpecialty.doctor_id, m.DoctorSpecialty.specialty_id)).all() if doctor_ids else []
    slots = db.scalars(select(m.AvailableSlot).where(
        m.AvailableSlot.doctor_id.in_(doctor_ids), *active_slot_filters,
    ).order_by(m.AvailableSlot.starts_at, m.AvailableSlot.id)).all() if doctor_ids else []
    return s.Directory(
        doctors=doctors, specialties=specialties, facilities=facilities,
        doctor_specialties=links, permitted_specialty_ids=permitted, slots=slots,
    )


def doctor_slots(db: Session, doctor_id: str, within_days: int | None):
    if db.get(m.Doctor, doctor_id) is None:
        raise HTTPException(404, "Doctor not found")
    return db.scalars(select(m.AvailableSlot).where(
        m.AvailableSlot.doctor_id == doctor_id, *slot_filter(datetime.now(UTC), within_days),
    ).order_by(m.AvailableSlot.starts_at, m.AvailableSlot.id)).all()
