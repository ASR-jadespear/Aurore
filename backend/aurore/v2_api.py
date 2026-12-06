from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from . import auth, core_models as cm, rls, v2_schemas as vs

auth_router = APIRouter(prefix="/api/auth", tags=["auth"])
v2_router = APIRouter(prefix="/api/v2", tags=["v2-rls"])


def _db_session(request: Request):
    with Session(request.app.state.engine) as db:
        yield db


def _engine(request: Request) -> Engine:
    return request.app.state.engine


DB = Annotated[Session, Depends(_db_session)]
EngineDep = Annotated[Engine, Depends(_engine)]
CurrentUser = Annotated[auth.AuthenticatedUser, Depends(auth.require_authenticated_user)]
PatientUser = Annotated[auth.AuthenticatedUser, Depends(auth.require_role("patient"))]
DoctorUser = Annotated[auth.AuthenticatedUser, Depends(auth.require_role("doctor"))]
AdminUser = Annotated[auth.AuthenticatedUser, Depends(auth.require_role("admin"))]


def _build_user_view(db: Session, account: cm.UserAccount) -> vs.AuthUserView:
    if account.role_code == "patient":
        profile = db.scalar(select(cm.PatientProfile).where(cm.PatientProfile.user_id == account.user_id))
        return vs.AuthUserView(
            user_id=account.user_id,
            email=account.email,
            role="patient",
            full_name=profile.full_name if profile else account.email,
            patient_id=profile.patient_id if profile else None,
            preferred_language=profile.preferred_language if profile else "en",
        )
    if account.role_code == "doctor":
        doc = db.scalar(select(cm.DoctorProfile).where(cm.DoctorProfile.user_id == account.user_id))
        return vs.AuthUserView(
            user_id=account.user_id,
            email=account.email,
            role="doctor",
            full_name=doc.full_name if doc else account.email,
            doctor_id=doc.doctor_id if doc else None,
            verified=doc.verified if doc else False,
        )
    return vs.AuthUserView(
        user_id=account.user_id,
        email=account.email,
        role="admin",
        full_name="Aurore System Admin",
    )


# ── Authentication (Argon2id + JWT) ──────────────────────────────────────────

@auth_router.post("/register", response_model=vs.AuthTokenResponse, status_code=201)
def register_patient(body: vs.AuthRegisterRequest, db: DB):
    email = body.email.lower()
    if "@" not in email or "." not in email.split("@", 1)[-1]:
        raise HTTPException(422, "Please provide a valid email address")
    with db.begin():
        existing = db.scalar(select(cm.UserAccount.user_id).where(cm.UserAccount.email == email))
        if existing is not None:
            raise HTTPException(409, "An account with this email already exists")

        now = datetime.now(UTC)
        user_id = uuid4()
        patient_id = uuid4()
        account = cm.UserAccount(
            user_id=user_id,
            email=email,
            password_hash=auth.hash_password(body.password),
            role_code="patient",
            status="active",
            created_at=now,
        )
        db.add(account)
        db.flush()

        profile = cm.PatientProfile(
            patient_id=patient_id,
            user_id=user_id,
            full_name=body.full_name,
            birth_year=None,
            preferred_language=body.preferred_language,
            district=body.district,
        )
        db.add(profile)
        db.flush()
        user_view = _build_user_view(db, account)

    token = auth.create_access_token(user_id, email, "patient")
    return vs.AuthTokenResponse(access_token=token, user=user_view)


@auth_router.post("/login", response_model=vs.AuthTokenResponse)
def login(body: vs.AuthLoginRequest, db: DB):
    account = auth.load_active_account(db, body.email)
    if account is None or not auth.verify_password(account.password_hash, body.password):
        raise HTTPException(401, "Invalid email or password")
    user_view = _build_user_view(db, account)
    token = auth.create_access_token(account.user_id, account.email, account.role_code)  # type: ignore[arg-type]
    return vs.AuthTokenResponse(access_token=token, user=user_view)


@auth_router.get("/me", response_model=vs.AuthUserView)
def me(user: CurrentUser, db: DB):
    account = db.get(cm.UserAccount, user.user_id)
    if account is None or account.status != "active":
        raise HTTPException(401, "Account is inactive or missing")
    return _build_user_view(db, account)


# ── Verified Doctor Directory (fn_doctor_match_score + v_available_doctor_slots) ──

@v2_router.get("/doctors", response_model=list[vs.CoreDoctorMatch])
def list_verified_doctors(
    user: CurrentUser,
    db: DB,
    category_id: Annotated[int | None, Query(ge=1, le=20)] = None,
    district: Annotated[str | None, Query(max_length=80)] = None,
):
    with rls.rls_transaction(db, role_code=user.role, user_id=user.user_id):
        rows = db.execute(
            text(
                """
                SELECT
                    v.doctor_id,
                    v.doctor_name,
                    v.initials,
                    v.verified,
                    v.specialty_name,
                    v.specialty_role,
                    v.facility_id,
                    v.facility_name,
                    v.district,
                    v.slot_id,
                    v.starts_at,
                    v.ends_at,
                    fn_doctor_match_score(v.doctor_id, :category_id, :district, now()) AS match_score
                FROM v_available_doctor_slots v
                WHERE (:district IS NULL OR v.district = :district)
                ORDER BY match_score DESC, v.starts_at ASC, v.doctor_name ASC
                """
            ),
            {"category_id": category_id, "district": district},
        ).mappings().all()

    grouped: dict[UUID, dict] = {}
    for row in rows:
        doc_id = row["doctor_id"]
        entry = grouped.get(doc_id)
        if entry is None:
            entry = {
                "doctor_id": doc_id,
                "full_name": row["doctor_name"],
                "initials": row["initials"],
                "verified": row["verified"],
                "specialty_name": row["specialty_name"],
                "specialty_role": row["specialty_role"],
                "facility_id": row["facility_id"],
                "facility_name": row["facility_name"],
                "district": row["district"],
                "match_score": row["match_score"],
                "open_slots": [],
            }
            grouped[doc_id] = entry
        if not any(slot["slotId"] == str(row["slot_id"]) for slot in entry["open_slots"]):
            entry["open_slots"].append({
                "slotId": str(row["slot_id"]),
                "startsAt": row["starts_at"].astimezone(UTC).isoformat(),
                "endsAt": row["ends_at"].astimezone(UTC).isoformat(),
            })

    return [vs.CoreDoctorMatch.model_validate(item) for item in grouped.values()]


# ── Patient RLS Endpoints ────────────────────────────────────────────────────

def _require_patient_id(db: Session, user_id: UUID) -> cm.PatientProfile:
    profile = db.scalar(select(cm.PatientProfile).where(cm.PatientProfile.user_id == user_id))
    if profile is None:
        raise HTTPException(404, "Patient profile not found")
    return profile


@v2_router.get("/patient/timeline", response_model=vs.PatientTimelineResponse)
def get_patient_timeline(user: PatientUser, db: DB):
    with rls.rls_transaction(db, role_code="patient", user_id=user.user_id):
        profile = _require_patient_id(db, user.user_id)
        adherence = db.scalar(
            text("SELECT fn_recorded_adherence(:pid, now() - INTERVAL '30 days', now() + INTERVAL '30 days')"),
            {"pid": profile.patient_id},
        )
        consultations = [
            {
                "consultationId": str(row["consultation_id"]),
                "doctorName": row["doctor_name"],
                "status": row["consultation_status"],
                "eventAt": row["event_at"].astimezone(UTC).isoformat(),
                "documentCount": row["document_count"],
                "prescriptionCount": row["prescription_count"],
                "followUpCount": row["follow_up_count"],
            }
            for row in db.execute(
                text("SELECT * FROM v_authorized_patient_timeline ORDER BY event_at DESC LIMIT 20")
            ).mappings().all()
        ]
        appointments = [
            {
                "appointmentId": str(row["appointment_id"]),
                "status": row["status"],
                "bookedAt": row["booked_at"].astimezone(UTC).isoformat(),
                "startsAt": row["starts_at"].astimezone(UTC).isoformat(),
                "doctorName": row["doctor_name"],
                "facilityName": row["facility_name"],
                "district": row["district"],
            }
            for row in db.execute(
                text(
                    """
                    SELECT a.appointment_id, a.status, a.booked_at, s.starts_at,
                           dp.full_name AS doctor_name, f.name AS facility_name, f.district
                    FROM appointment a
                    JOIN availability_slot s ON s.slot_id = a.slot_id
                    JOIN doctor_profile dp ON dp.doctor_id = s.doctor_id
                    JOIN facility f ON f.facility_id = s.facility_id
                    ORDER BY s.starts_at DESC
                    LIMIT 20
                    """
                )
            ).mappings().all()
        ]
        due_meds = [
            vs.DueMedicationItem(
                schedule_id=row["schedule_id"],
                event_id=row["event_id"],
                medicine_text=row["medicine_text"],
                dose_amount=row["dose_amount"],
                dose_unit=row["dose_unit"],
                recurrence_code=row["recurrence_code"],
                due_at=row["due_at"].astimezone(UTC),
                event_status=row["event_status"],
                taken_at=row["taken_at"].astimezone(UTC) if row["taken_at"] else None,
            )
            for row in db.execute(
                text("SELECT * FROM v_due_medications ORDER BY due_at ASC LIMIT 30")
            ).mappings().all()
        ]
        observations = [
            vs.ObservationView.model_validate(item)
            for item in db.scalars(
                select(cm.HealthObservation).order_by(cm.HealthObservation.observed_at.desc()).limit(30)
            ).all()
        ]
        summaries = [
            vs.ObservationDailySummaryView.model_validate(item)
            for item in db.scalars(
                select(cm.ObservationDailySummary).order_by(cm.ObservationDailySummary.summary_date.desc()).limit(20)
            ).all()
        ]
        follow_ups = [
            {
                "followUpId": str(row["follow_up_id"]),
                "doctorName": row["doctor_name"],
                "dueAt": row["due_at"].astimezone(UTC).isoformat(),
                "status": row["status"],
                "isOverdue": bool(row["is_overdue"]),
            }
            for row in db.execute(
                text("SELECT * FROM v_followup_overview ORDER BY due_at ASC LIMIT 20")
            ).mappings().all()
        ]
        grants = [
            vs.AccessGrantView(
                grant_id=row["grant_id"],
                patient_id=row["patient_id"],
                doctor_id=row["doctor_id"],
                doctor_name=row["doctor_name"],
                scope=row["scope"],
                granted_at=row["granted_at"].astimezone(UTC),
                valid_until=row["valid_until"].astimezone(UTC) if row["valid_until"] else None,
                revoked_at=row["revoked_at"].astimezone(UTC) if row["revoked_at"] else None,
            )
            for row in db.execute(
                text(
                    """
                    SELECT g.*, dp.full_name AS doctor_name
                    FROM record_access_grant g
                    JOIN doctor_profile dp ON dp.doctor_id = g.doctor_id
                    ORDER BY g.granted_at DESC
                    """
                )
            ).mappings().all()
        ]
        return vs.PatientTimelineResponse(
            patient_id=profile.patient_id,
            full_name=profile.full_name,
            adherence_pct=adherence,
            consultations=consultations,
            appointments=appointments,
            due_medications=due_meds,
            observations=observations,
            daily_summaries=summaries,
            follow_ups=follow_ups,
            grants=grants,
        )


@v2_router.post("/patient/appointments", status_code=201)
def reserve_core_appointment(body: vs.ReserveCoreSlotRequest, user: PatientUser, db: DB, engine: EngineDep):
    with rls.rls_transaction(db, role_code="patient", user_id=user.user_id):
        profile = _require_patient_id(db, user.user_id)
        patient_id = profile.patient_id

    rls.call_procedure_autocommit(
        engine,
        role_code="patient",
        user_id=user.user_id,
        proc_call_sql="CALL pr_reserve_appointment(%s, %s, %s)",
        params=(patient_id, body.slot_id, user.user_id),
    )
    return {"status": "confirmed", "slotId": str(body.slot_id)}


@v2_router.post("/patient/doses/{event_id}")
def log_dose_event(event_id: UUID, body: vs.LogDoseRequest, user: PatientUser, db: DB):
    with rls.rls_transaction(db, role_code="patient", user_id=user.user_id):
        event = db.get(cm.DoseEvent, event_id)
        if event is None:
            raise HTTPException(404, "Dose event not found")
        event.event_status = body.status
        event.taken_at = datetime.now(UTC) if body.status == "taken" else None
        db.flush()
        return {"eventId": str(event.event_id), "eventStatus": event.event_status}


@v2_router.post("/patient/observations", status_code=201)
def add_observations_batch(body: vs.BatchObservationsRequest, user: PatientUser, db: DB):
    with rls.rls_transaction(db, role_code="patient", user_id=user.user_id):
        profile = _require_patient_id(db, user.user_id)
        now = datetime.now(UTC)
        created = []
        for item in body.observations:
            obs = cm.HealthObservation(
                observation_id=uuid4(),
                patient_id=profile.patient_id,
                observation_type=item.observation_type,
                reading=item.reading,
                unit=item.unit,
                observed_at=item.observed_at or now,
            )
            db.add(obs)
            created.append(obs)
        db.flush()
        summaries = db.scalars(
            select(cm.ObservationDailySummary).order_by(cm.ObservationDailySummary.summary_date.desc()).limit(10)
        ).all()
        return {
            "insertedCount": len(created),
            "dailySummaries": [vs.ObservationDailySummaryView.model_validate(s).model_dump(by_alias=True) for s in summaries],
        }


@v2_router.post("/patient/grants", response_model=vs.AccessGrantView, status_code=201)
def create_access_grant(body: vs.CreateAccessGrantRequest, user: PatientUser, db: DB):
    with rls.rls_transaction(db, role_code="patient", user_id=user.user_id):
        profile = _require_patient_id(db, user.user_id)
        doctor = db.get(cm.DoctorProfile, body.doctor_id)
        if doctor is None:
            raise HTTPException(404, "Doctor profile not found")
        now = datetime.now(UTC)
        grant = cm.RecordAccessGrant(
            grant_id=uuid4(),
            patient_id=profile.patient_id,
            doctor_id=doctor.doctor_id,
            scope=body.scope,
            granted_at=now,
            valid_until=now + timedelta(days=body.valid_days),
            revoked_at=None,
        )
        db.add(grant)
        db.flush()
        return vs.AccessGrantView(
            grant_id=grant.grant_id,
            patient_id=grant.patient_id,
            doctor_id=grant.doctor_id,
            doctor_name=doctor.full_name,
            scope=grant.scope,
            granted_at=grant.granted_at,
            valid_until=grant.valid_until,
            revoked_at=grant.revoked_at,
        )


@v2_router.post("/patient/grants/{grant_id}/revoke")
def revoke_access_grant(grant_id: UUID, user: PatientUser, db: DB):
    with rls.rls_transaction(db, role_code="patient", user_id=user.user_id):
        grant = db.get(cm.RecordAccessGrant, grant_id)
        if grant is None:
            raise HTTPException(404, "Access grant not found")
        if grant.revoked_at is None:
            grant.revoked_at = datetime.now(UTC)
            db.flush()
        return {"grantId": str(grant.grant_id), "revokedAt": grant.revoked_at.astimezone(UTC).isoformat()}


# ── Doctor RLS Endpoints ─────────────────────────────────────────────────────

def _require_doctor(db: Session, user_id: UUID) -> cm.DoctorProfile:
    doc = db.scalar(select(cm.DoctorProfile).where(cm.DoctorProfile.user_id == user_id))
    if doc is None:
        raise HTTPException(404, "Doctor profile not found")
    return doc


@v2_router.get("/doctor/workspace")
def get_doctor_workspace(user: DoctorUser, db: DB):
    with rls.rls_transaction(db, role_code="doctor", user_id=user.user_id):
        doc = _require_doctor(db, user.user_id)
        shared_patients = [
            {
                "patientId": str(row.patient_id),
                "fullName": row.full_name,
                "district": row.district,
                "preferredLanguage": row.preferred_language,
            }
            for row in db.scalars(select(cm.PatientProfile).order_by(cm.PatientProfile.full_name)).all()
        ]
        consultations = [
            {
                "consultationId": str(row.consultation_id),
                "patientId": str(row.patient_id),
                "status": row.status,
                "summaryNote": row.summary_note,
                "createdAt": row.created_at.astimezone(UTC).isoformat(),
                "finalizedAt": row.finalized_at.astimezone(UTC).isoformat() if row.finalized_at else None,
            }
            for row in db.scalars(
                select(cm.Consultation).where(cm.Consultation.doctor_id == doc.doctor_id).order_by(cm.Consultation.created_at.desc())
            ).all()
        ]
        prescriptions = [
            {
                "prescriptionId": str(row.prescription_id),
                "patientId": str(row.patient_id),
                "consultationId": str(row.consultation_id) if row.consultation_id else None,
                "status": row.status,
                "issuedAt": row.issued_at.astimezone(UTC).isoformat(),
                "confirmedAt": row.confirmed_at.astimezone(UTC).isoformat() if row.confirmed_at else None,
            }
            for row in db.scalars(
                select(cm.Prescription).order_by(cm.Prescription.issued_at.desc()).limit(25)
            ).all()
        ]
        shared_observations = [
            vs.ObservationView.model_validate(item).model_dump(by_alias=True)
            for item in db.scalars(
                select(cm.HealthObservation).order_by(cm.HealthObservation.observed_at.desc()).limit(25)
            ).all()
        ]
        return {
            "doctor": {
                "doctorId": str(doc.doctor_id),
                "fullName": doc.full_name,
                "registrationNo": doc.registration_no,
                "verified": doc.verified,
            },
            "sharedPatients": shared_patients,
            "consultations": consultations,
            "prescriptions": prescriptions,
            "sharedObservations": shared_observations,
        }


@v2_router.post("/doctor/consultations", status_code=201)
def create_consultation(body: vs.CreateConsultationRequest, user: DoctorUser, db: DB):
    with rls.rls_transaction(db, role_code="doctor", user_id=user.user_id):
        doc = _require_doctor(db, user.user_id)
        consult = cm.Consultation(
            consultation_id=uuid4(),
            appointment_id=body.appointment_id,
            patient_id=body.patient_id,
            doctor_id=doc.doctor_id,
            status="open",
            summary_note=body.summary_note,
            created_at=datetime.now(UTC),
            finalized_at=None,
        )
        db.add(consult)
        db.flush()
        return {
            "consultationId": str(consult.consultation_id),
            "status": consult.status,
        }


@v2_router.post("/doctor/consultations/{consultation_id}/finalize")
def finalize_consultation(consultation_id: UUID, user: DoctorUser, engine: EngineDep):
    rls.call_procedure_autocommit(
        engine,
        role_code="doctor",
        user_id=user.user_id,
        proc_call_sql="CALL pr_finalize_consultation(%s, %s)",
        params=(consultation_id, user.user_id),
    )
    return {"consultationId": str(consultation_id), "status": "finalized"}


@v2_router.post("/doctor/prescriptions", status_code=201)
def create_prescription(body: vs.CreatePrescriptionRequest, user: DoctorUser, db: DB):
    with rls.rls_transaction(db, role_code="doctor", user_id=user.user_id):
        doc = _require_doctor(db, user.user_id)
        rx = cm.Prescription(
            prescription_id=uuid4(),
            consultation_id=body.consultation_id,
            patient_id=body.patient_id,
            prescribed_by=doc.doctor_id,
            status="pending_confirmation",
            issued_at=datetime.now(UTC),
            confirmed_at=None,
        )
        db.add(rx)
        db.flush()
        for item in body.items:
            db.add(
                cm.PrescriptionItem(
                    item_id=uuid4(),
                    prescription_id=rx.prescription_id,
                    medicine_text=item.medicine_text,
                    dose_amount=item.dose_amount,
                    dose_unit=item.dose_unit,
                    recurrence_code=item.recurrence_code,
                    duration_days=item.duration_days,
                    instructions=item.instructions,
                    item_status="pending",
                )
            )
        db.flush()
        return {"prescriptionId": str(rx.prescription_id), "status": rx.status}


@v2_router.post("/doctor/prescriptions/{prescription_id}/confirm")
def confirm_prescription(prescription_id: UUID, user: DoctorUser, engine: EngineDep):
    rls.call_procedure_autocommit(
        engine,
        role_code="doctor",
        user_id=user.user_id,
        proc_call_sql="CALL pr_confirm_prescription(%s, %s)",
        params=(prescription_id, user.user_id),
    )
    return {"prescriptionId": str(prescription_id), "status": "confirmed"}


# ── Admin & Analytical Reporting Endpoints (Q06–Q12 under least-privilege roles) ─

@v2_router.get("/admin/overview")
def get_admin_overview(user: AdminUser, db: DB):
    with rls.rls_transaction(db, role_code="admin", user_id=user.user_id):
        doctors = [
            {
                "doctorId": str(doc.doctor_id),
                "fullName": doc.full_name,
                "registrationNo": doc.registration_no,
                "verified": doc.verified,
            }
            for doc in db.scalars(select(cm.DoctorProfile).order_by(cm.DoctorProfile.full_name)).all()
        ]
        audit_events = [
            {
                "auditId": row.audit_id,
                "entityType": row.entity_type,
                "entityId": str(row.entity_id),
                "action": row.action,
                "metadata": row.metadata_json,
                "changedAt": row.changed_at.astimezone(UTC).isoformat(),
            }
            for row in db.scalars(select(cm.AuditEvent).order_by(cm.AuditEvent.audit_id.desc()).limit(25)).all()
        ]
        return {"doctors": doctors, "auditEvents": audit_events}


@v2_router.post("/admin/doctors/{doctor_id}/verify")
def verify_doctor(doctor_id: UUID, body: vs.VerifyDoctorRequest, user: AdminUser, db: DB):
    with rls.rls_transaction(db, role_code="admin", user_id=user.user_id):
        doc = db.get(cm.DoctorProfile, doctor_id)
        if doc is None:
            raise HTTPException(404, "Doctor profile not found")
        doc.verified = body.verified
        db.add(
            cm.AuditEvent(
                actor_user_id=user.user_id,
                entity_type="doctor_profile",
                entity_id=doc.doctor_id,
                action="verification_updated",
                metadata_json={"verified": body.verified},
                changed_at=datetime.now(UTC),
            )
        )
        db.flush()
        return {"doctorId": str(doc.doctor_id), "verified": doc.verified}


@v2_router.get("/reports/analytics", response_model=vs.AnalyticsResponse)
def get_analytical_reports(user: Annotated[auth.AuthenticatedUser, Depends(auth.require_role("admin", "doctor"))], db: DB):
    # Analytical queries Q06-Q12: Q07/Q08/Q09 run strictly via aggregated views (aurore_report_db),
    # while Q06/Q10/Q11/Q12 aggregate operational metrics without returning patient-identifiable rows.
    with rls.rls_transaction(db, role_code="report", user_id=user.user_id):
        q07_q08 = [
            {
                "month": row["month_start"].isoformat(),
                "monthlyCount": int(row["monthly_count"]),
                "runningTotal": int(row["running_total"]),
                "previousMonth": int(row["prev_month"]) if row["prev_month"] is not None else None,
                "pctChange": float(row["pct_change"]) if row["pct_change"] is not None else None,
            }
            for row in db.execute(
                text(
                    """
                    WITH monthly AS (
                        SELECT month_start, SUM(consultation_count)::BIGINT AS monthly_count
                        FROM v_monthly_consultation_counts
                        GROUP BY month_start
                    )
                    SELECT
                        month_start,
                        monthly_count,
                        SUM(monthly_count) OVER (ORDER BY month_start) AS running_total,
                        LAG(monthly_count) OVER (ORDER BY month_start) AS prev_month,
                        ROUND(
                            (monthly_count - LAG(monthly_count) OVER (ORDER BY month_start)) * 100.0
                            / NULLIF(LAG(monthly_count) OVER (ORDER BY month_start), 0),
                            2
                        ) AS pct_change
                    FROM monthly
                    ORDER BY month_start
                    """
                )
            ).mappings().all()
        ]
        q09 = [
            {
                "recurrenceCode": row["recurrence_code"],
                "totalEvents": int(row["total_events"]),
                "takenEvents": int(row["taken_events"]),
                "adherencePct": float(row["adherence_pct"]) if row["adherence_pct"] is not None else None,
            }
            for row in db.execute(
                text("SELECT * FROM v_adherence_by_schedule ORDER BY recurrence_code")
            ).mappings().all()
        ]

    # Non-PII operational aggregate queries Q06, Q10, Q11, Q12
    with db.begin():
        q06 = [
            {
                "district": row["district"],
                "doctorName": row["doctor_name"],
                "confirmedBookings": int(row["confirmed_bookings"]),
                "districtRank": int(row["district_rank"]),
            }
            for row in db.execute(
                text(
                    """
                    SELECT
                        f.district,
                        dp.full_name AS doctor_name,
                        COUNT(a.appointment_id)::BIGINT AS confirmed_bookings,
                        DENSE_RANK() OVER (PARTITION BY f.district ORDER BY COUNT(a.appointment_id) DESC) AS district_rank
                    FROM doctor_profile dp
                    JOIN availability_slot s ON s.doctor_id = dp.doctor_id
                    JOIN facility f ON f.facility_id = s.facility_id
                    LEFT JOIN appointment a ON a.slot_id = s.slot_id AND a.status IN ('confirmed', 'completed')
                    GROUP BY f.district, dp.doctor_id, dp.full_name
                    ORDER BY f.district, district_rank, dp.full_name
                    """
                )
            ).mappings().all()
        ]
        q10 = [
            {
                "facilityName": row["facility_name"] or "ALL FACILITIES",
                "specialtyName": row["specialty_name"] or "ALL SPECIALTIES",
                "bookingCount": int(row["booking_count"]),
            }
            for row in db.execute(
                text(
                    """
                    SELECT
                        f.name AS facility_name,
                        sp.name AS specialty_name,
                        COUNT(a.appointment_id)::BIGINT AS booking_count
                    FROM appointment a
                    JOIN availability_slot s ON s.slot_id = a.slot_id
                    JOIN facility f ON f.facility_id = s.facility_id
                    JOIN doctor_specialty ds ON ds.doctor_id = s.doctor_id AND ds.role = 'primary'
                    JOIN specialty sp ON sp.specialty_id = ds.specialty_id
                    WHERE a.status IN ('confirmed', 'completed')
                    GROUP BY ROLLUP(f.name, sp.name)
                    ORDER BY f.name NULLS LAST, sp.name NULLS LAST
                    """
                )
            ).mappings().all()
        ]
        q11 = [
            {
                "weekStart": row["week_start"].date().isoformat(),
                "observationType": row["observation_type"],
                "unit": row["unit"],
                "avgReading": float(row["avg_reading"]),
                "minReading": float(row["min_reading"]),
                "maxReading": float(row["max_reading"]),
                "sampleCount": int(row["sample_count"]),
            }
            for row in db.execute(
                text(
                    """
                    SELECT
                        DATE_TRUNC('week', observed_at) AS week_start,
                        observation_type,
                        unit,
                        ROUND(AVG(reading), 2) AS avg_reading,
                        MIN(reading) AS min_reading,
                        MAX(reading) AS max_reading,
                        COUNT(*)::BIGINT AS sample_count
                    FROM health_observation
                    GROUP BY DATE_TRUNC('week', observed_at), observation_type, unit
                    ORDER BY week_start DESC, observation_type
                    LIMIT 25
                    """
                )
            ).mappings().all()
        ]
        q12 = [
            {
                "complaintName": row["complaint_name"],
                "categoryName": row["category_name"] or "Unfinished",
                "sessionCount": int(row["session_count"]),
            }
            for row in db.execute(
                text(
                    """
                    SELECT
                        cc.name_en AS complaint_name,
                        cat.display_name_en AS category_name,
                        COUNT(*)::BIGINT AS session_count
                    FROM intake_session s
                    JOIN rule_set rs ON rs.rule_set_id = s.rule_set_id
                    JOIN complaint_category cc ON cc.complaint_id = rs.complaint_id
                    LEFT JOIN referral_result rr ON rr.session_id = s.session_id
                    LEFT JOIN care_category cat ON cat.category_id = rr.category_id
                    GROUP BY cc.name_en, cat.display_name_en
                    ORDER BY session_count DESC
                    """
                )
            ).mappings().all()
        ]

    return vs.AnalyticsResponse(
        q06_doctor_district_ranking=q06,
        q07_q08_monthly_trends=q07_q08,
        q09_adherence_by_schedule=q09,
        q10_facility_specialty_rollup=q10,
        q11_observation_weekly_stats=q11,
        q12_intake_outcome_distribution=q12,
    )
