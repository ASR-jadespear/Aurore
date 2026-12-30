from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from aurore import core_models as cm, core_seed
from aurore.benchmark_seed import capture_explain_plans, run_benchmark_seed
from aurore.main import create_app


def _login(client: TestClient, email: str, password: str = core_seed.DEMO_PASSWORD) -> dict:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_argon2id_auth_register_login_and_rbac(engine):
    with TestClient(create_app(engine), base_url="http://localhost", client=("127.0.0.1", 5060)) as client:
        assert client.get("/api/auth/me").status_code == 401
        assert client.post("/api/auth/login", json={"email": "alex@aurore.local", "password": "wrong"}).status_code == 401

        alex = _login(client, "alex@aurore.local")
        assert alex["user"]["role"] == "patient"
        assert alex["user"]["patientId"] == str(core_seed.PATIENT_ALEX_ID)

        mina = _login(client, "mina@aurore.local")
        assert mina["user"]["role"] == "doctor"
        assert mina["user"]["verified"] is True

        admin = _login(client, "admin@aurore.local")
        assert admin["user"]["role"] == "admin"

        # Role enforcement: patient cannot hit doctor/admin endpoints
        assert client.get("/api/v2/doctor/workspace", headers=_auth_headers(alex["accessToken"])).status_code == 403
        assert client.get("/api/v2/admin/overview", headers=_auth_headers(mina["accessToken"])).status_code == 403
        assert client.get("/api/v2/patient/timeline", headers=_auth_headers(mina["accessToken"])).status_code == 403

        # Register a brand-new synthetic patient
        reg = client.post(
            "/api/auth/register",
            json={
                "email": "new.patient@aurore.local",
                "password": "StrongPassword123",
                "fullName": "Tariq Hasan",
                "preferredLanguage": "bn",
                "district": "Dhaka",
            },
        )
        assert reg.status_code == 201, reg.text
        reg_data = reg.json()
        assert reg_data["user"]["role"] == "patient"
        assert client.get("/api/auth/me", headers=_auth_headers(reg_data["accessToken"])).status_code == 200


def test_rls_isolation_across_patients_doctors_and_report_role(engine):
    with TestClient(create_app(engine), base_url="http://localhost", client=("127.0.0.1", 5061)) as client:
        alex_tok = _login(client, "alex@aurore.local")["accessToken"]
        nabila_tok = _login(client, "nabila@aurore.local")["accessToken"]
        mina_tok = _login(client, "mina@aurore.local")["accessToken"]
        maya_tok = _login(client, "maya@aurore.local")["accessToken"]

        # Nabila adds a private observation
        nabila_obs = client.post(
            "/api/v2/patient/observations",
            headers=_auth_headers(nabila_tok),
            json={"observations": [{"observationType": "Nabila Private Glucose", "reading": 105, "unit": "mg/dL"}]},
        )
        assert nabila_obs.status_code == 201

        # Alex cannot see Nabila's observation
        alex_tl = client.get("/api/v2/patient/timeline", headers=_auth_headers(alex_tok)).json()
        assert all(item["observationType"] != "Nabila Private Glucose" for item in alex_tl["observations"])

        # Dr. Mina has an active grant from Alex -> sees Alex, NOT Nabila
        mina_ws = client.get("/api/v2/doctor/workspace", headers=_auth_headers(mina_tok)).json()
        mina_patient_ids = {p["patientId"] for p in mina_ws["sharedPatients"]}
        assert str(core_seed.PATIENT_ALEX_ID) in mina_patient_ids
        assert str(core_seed.PATIENT_NABILA_ID) not in mina_patient_ids

        # Dr. Maya has NO grant from Alex -> cannot see Alex until Alex grants access
        maya_before = client.get("/api/v2/doctor/workspace", headers=_auth_headers(maya_tok)).json()
        assert str(core_seed.PATIENT_ALEX_ID) not in {p["patientId"] for p in maya_before["sharedPatients"]}

        grant = client.post(
            "/api/v2/patient/grants",
            headers=_auth_headers(alex_tok),
            json={"doctorId": str(core_seed.DOCTOR_MAYA_ID), "scope": "full_records", "validDays": 7},
        )
        assert grant.status_code == 201, grant.text
        grant_id = grant.json()["grantId"]

        maya_after = client.get("/api/v2/doctor/workspace", headers=_auth_headers(maya_tok)).json()
        assert str(core_seed.PATIENT_ALEX_ID) in {p["patientId"] for p in maya_after["sharedPatients"]}

        # Revoking grant immediately removes Dr. Maya's RLS access
        revoked = client.post(f"/api/v2/patient/grants/{grant_id}/revoke", headers=_auth_headers(alex_tok))
        assert revoked.status_code == 200
        maya_revoked = client.get("/api/v2/doctor/workspace", headers=_auth_headers(maya_tok)).json()
        assert str(core_seed.PATIENT_ALEX_ID) not in {p["patientId"] for p in maya_revoked["sharedPatients"]}

    # Verify PostgreSQL DB-level privilege isolation directly for aurore_report_db & aurore_patient_db
    with Session(engine) as db, db.begin():
        db.execute(text("SET LOCAL ROLE aurore_report_db"))
        # Aggregated views succeed
        assert db.execute(text("SELECT * FROM v_monthly_consultation_counts")).all() is not None
        assert db.execute(text("SELECT * FROM v_adherence_by_schedule")).all() is not None
        # Identifiable patient-level tables MUST be denied
        with pytest.raises(ProgrammingError):
            db.execute(text("SELECT * FROM patient_profile"))

    with Session(engine) as db, db.begin():
        db.execute(text("SET LOCAL ROLE aurore_patient_db"))
        with pytest.raises(ProgrammingError):
            db.execute(text("INSERT INTO care_category (category_id, display_name_en, kind) VALUES (99, 'Fake', 'general')"))


def test_plsql_functions_procedures_concurrency_and_rollback(engine):
    with Session(engine) as db:
        # FN-01: fn_next_due_at
        due = db.scalar(
            text("SELECT fn_next_due_at(:sid, now())"),
            {"sid": core_seed.SEED_SCHEDULE_ID},
        )
        assert due is not None

        # FN-02: fn_recorded_adherence (1 taken out of 2 seeded = 50.00%)
        adh = db.scalar(
            text("SELECT fn_recorded_adherence(:pid, now() - INTERVAL '7 days', now() + INTERVAL '7 days')"),
            {"pid": core_seed.PATIENT_ALEX_ID},
        )
        assert adh == Decimal("50.00")

        # FN-03: fn_doctor_match_score returns 0 for unverified Dr. Sami, >0 for verified Dr. Mina
        mina_score = db.scalar(
            text("SELECT fn_doctor_match_score(:did, 1::smallint, 'Dhaka', now())"),
            {"did": core_seed.DOCTOR_MINA_ID},
        )
        sami_score = db.scalar(
            text("SELECT fn_doctor_match_score(:did, 1::smallint, 'Narayanganj', now())"),
            {"did": core_seed.DOCTOR_SAMI_ID},
        )
        assert mina_score > Decimal("50.00")
        assert sami_score == Decimal("0.00")

    with TestClient(create_app(engine), base_url="http://localhost", client=("127.0.0.1", 5062)) as client:
        alex_tok = _login(client, "alex@aurore.local")["accessToken"]
        nabila_tok = _login(client, "nabila@aurore.local")["accessToken"]
        mina_tok = _login(client, "mina@aurore.local")["accessToken"]

        # PR-01 concurrent booking race test via CALL pr_reserve_appointment
        def book(token: str):
            return client.post(
                "/api/v2/patient/appointments",
                headers=_auth_headers(token),
                json={"slotId": str(core_seed.SLOT_MAYA_1_ID)},
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            res = [f.result() for f in (pool.submit(book, alex_tok), pool.submit(book, nabila_tok))]
        assert sorted(r.status_code for r in res) == [201, 409]

        # PR-02: doctor creates consultation + prescription (once_daily + weekdays_only cursor) -> confirm
        consult = client.post(
            "/api/v2/doctor/consultations",
            headers=_auth_headers(mina_tok),
            json={"patientId": str(core_seed.PATIENT_ALEX_ID), "summaryNote": "Synthetic follow-up"},
        )
        assert consult.status_code == 201, consult.text
        consult_id = consult.json()["consultationId"]

        rx = client.post(
            "/api/v2/doctor/prescriptions",
            headers=_auth_headers(mina_tok),
            json={
                "patientId": str(core_seed.PATIENT_ALEX_ID),
                "consultationId": consult_id,
                "items": [
                    {"medicineText": "Synthetic Tears Drop", "doseAmount": 1, "doseUnit": "drop", "recurrenceCode": "twice_daily", "durationDays": 3},
                    {"medicineText": "Synthetic Weekday Supplement", "doseAmount": 500, "doseUnit": "mg", "recurrenceCode": "weekdays_only", "durationDays": 7},
                ],
            },
        )
        assert rx.status_code == 201, rx.text
        rx_id = rx.json()["prescriptionId"]

        confirmed = client.post(f"/api/v2/doctor/prescriptions/{rx_id}/confirm", headers=_auth_headers(mina_tok))
        assert confirmed.status_code == 200, confirmed.text

        # Confirming again fails cleanly (409) without partial side effects
        assert client.post(f"/api/v2/doctor/prescriptions/{rx_id}/confirm", headers=_auth_headers(mina_tok)).status_code == 409

        # PR-03: finalize consultation
        finalized = client.post(f"/api/v2/doctor/consultations/{consult_id}/finalize", headers=_auth_headers(mina_tok))
        assert finalized.status_code == 200, finalized.text

        # Rollback test: empty prescription (0 items) must fail in pr_confirm_prescription with 0 schedules created
        empty_rx_id = uuid4()
        with Session(engine) as db, db.begin():
            db.add(cm.Prescription(
                prescription_id=empty_rx_id,
                patient_id=core_seed.PATIENT_ALEX_ID,
                prescribed_by=core_seed.DOCTOR_MINA_ID,
                status="draft",
                issued_at=datetime.now(UTC),
            ))
        fail_confirm = client.post(f"/api/v2/doctor/prescriptions/{empty_rx_id}/confirm", headers=_auth_headers(mina_tok))
        assert fail_confirm.status_code == 422
        with Session(engine) as db:
            assert db.get(cm.Prescription, empty_rx_id).status == "draft"


def test_triggers_statement_batch_exclusion_and_analytics(engine):
    # TR-03 statement trigger: test 1, 100, and 1,000-row batch inserts in health_observation
    now = datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0)
    with Session(engine) as db, db.begin():
        for batch_size in (1, 100, 1000):
            db.add_all([
                cm.HealthObservation(
                    observation_id=uuid4(),
                    patient_id=core_seed.PATIENT_NABILA_ID,
                    observation_type="Batch Heart Rate",
                    reading=Decimal("70.000") + Decimal(i % 10),
                    unit="bpm",
                    observed_at=now,
                )
                for i in range(batch_size)
            ])
            db.flush()

    with Session(engine) as db:
        summary = db.get(
            cm.ObservationDailySummary,
            (core_seed.PATIENT_NABILA_ID, "Batch Heart Rate", "bpm", now.date()),
        )
        assert summary is not None
        assert summary.reading_count == 1101
        assert summary.min_reading == Decimal("70.000")
        assert summary.max_reading == Decimal("79.000")

    # TR-01 BEFORE trigger rejects mismatched schedule patient_id
    with pytest.raises(IntegrityError), Session(engine) as db, db.begin():
        db.add(cm.MedicationSchedule(
            schedule_id=uuid4(),
            item_id=core_seed.SEED_RX_ITEM_ID,
            patient_id=core_seed.PATIENT_NABILA_ID,  # parent prescription belongs to Alex!
            starts_on=now.date(),
            ends_on=now.date() + timedelta(days=3),
            recurrence_code="once_daily",
            time_of_day=now.time(),
            status="active",
        ))

    # TR-02 AFTER UPDATE trigger on prescription_item emits audit_event
    with Session(engine) as db, db.begin():
        item = db.get(cm.PrescriptionItem, core_seed.SEED_RX_ITEM_ID)
        item.dose_amount = Decimal("2000.00")
        db.flush()
    with Session(engine) as db:
        audit = db.scalar(
            select(cm.AuditEvent).where(
                cm.AuditEvent.entity_type == "prescription_item",
                cm.AuditEvent.entity_id == core_seed.SEED_RX_ITEM_ID,
            )
        )
        assert audit is not None
        assert audit.metadata_json["new_dose_amount"] == 2000

    # btree_gist exclusion constraint prevents overlapping active slots for same doctor
    with pytest.raises(IntegrityError), Session(engine) as db, db.begin():
        slot = db.get(cm.AvailabilitySlot, core_seed.SLOT_MINA_1_ID)
        db.add(cm.AvailabilitySlot(
            slot_id=uuid4(),
            doctor_id=slot.doctor_id,
            facility_id=slot.facility_id,
            starts_at=slot.starts_at + timedelta(minutes=15),
            ends_at=slot.ends_at + timedelta(minutes=15),
            slot_status="available",
        ))

    # session_answer trigger rejects option belonging to a different question
    with Session(engine) as db, db.begin():
        db.add(cm.CoreQuestion(question_id=2, complaint_id=1, prompt_en="Q2", answer_type="single_choice"))
        db.flush()
        db.add(cm.CoreQuestionOption(option_id=99, question_id=2, option_code="q2opt", label_en="Q2 Option"))
    with pytest.raises(IntegrityError), Session(engine) as db, db.begin():
        db.add(cm.SessionAnswer(
            answer_id=uuid4(),
            session_id=core_seed.SEED_INTAKE_SESSION_ID,
            question_id=1,
            option_id=99,  # belongs to question_id=2!
            answered_at=now,
        ))

    # Admin verification & Analytical reports (Q06-Q12)
    with TestClient(create_app(engine), base_url="http://localhost", client=("127.0.0.1", 5063)) as client:
        admin_tok = _login(client, "admin@aurore.local")["accessToken"]
        analytics = client.get("/api/v2/reports/analytics", headers=_auth_headers(admin_tok))
        assert analytics.status_code == 200, analytics.text
        report = analytics.json()
        assert len(report["q06DoctorDistrictRanking"]) >= 1
        assert len(report["q07Q08MonthlyTrends"]) >= 1
        assert len(report["q09AdherenceBySchedule"]) >= 1
        assert len(report["q11ObservationWeeklyStats"]) >= 1
        assert len(report["q12IntakeOutcomeDistribution"]) >= 1


def test_benchmark_seeder_and_explain_plans(engine):
    with Session(engine) as db, db.begin():
        counts = run_benchmark_seed(db, scale="quick")
        assert counts["patient_profile"] >= 50
        assert counts["dose_event"] >= 900
        plans = capture_explain_plans(db)
        assert "Q01_patient_timeline" in plans
        assert "Q02_verified_doctor_search" in plans
        assert "Q04_historical_prescriptions" in plans
        assert any("Execution Time" in line for line in plans["Q01_patient_timeline"])
