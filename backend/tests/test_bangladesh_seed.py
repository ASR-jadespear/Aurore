from collections import defaultdict
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from aurore import bangladesh_seed as seed
from aurore.main import create_app
from test_platform_schema import platform_engine  # Existing disposable migrated database fixture.


DEFAULT = seed.Settings(1000, 300, 320, 1600, 12000, 2027, date(2027, 1, 1), 21)


def test_default_plan_is_deterministic_and_covers_each_district():
    plan = seed.make_plan(DEFAULT)
    assert plan == seed.make_plan(DEFAULT)
    assert plan != seed.make_plan(replace(DEFAULT, seed=2028))
    assert plan.counts() == {
        "divisions": 8, "districts": 64, "localities": 300, "facilities": 320,
        "doctors": 1600, "patients": 1000, "future_slots": {"core": 6000, "demo": 6000},
        "portal_login_accounts": 4, "historical_portal_visits": 2,
    }
    specialties = defaultdict(set)
    for doctor in plan.doctors:
        specialties[doctor.facility.locality.district].add(doctor.specialty)
        assert doctor.name.startswith(seed.LABEL)
    assert len(specialties) == 64
    assert all(values == {0, 1, 2} for values in specialties.values())
    assert {doctor.facility for doctor in plan.doctors} == set(plan.facilities)


def test_slot_identity_and_time_windows_are_safe_across_rolling_dates():
    first = seed.make_plan(DEFAULT).slots
    second = seed.make_plan(replace(DEFAULT, as_of=DEFAULT.as_of + timedelta(days=1))).slots
    near_term = {(slot.doctor.id, slot.surface) for slot in first if slot.start.date() == DEFAULT.as_of + timedelta(days=1)}
    assert len(near_term) == 3200
    assert len({slot.id for slot in first}) == 12000
    assert set(first) & set(second)
    by_doctor = defaultdict(list)
    for slot in set(first + second):
        by_doctor[slot.doctor.id].append(slot.start)
    for starts in by_doctor.values():
        starts.sort()
        assert all(right - left >= seed.SLOT_LENGTH for left, right in zip(starts, starts[1:]))


def test_rejects_inadequate_counts_and_dry_run_does_not_connect(monkeypatch, capsys):
    with pytest.raises(ValueError, match="enough doctors"):
        seed.make_plan(replace(DEFAULT, doctors=320))
    with pytest.raises(ValueError, match="2 slots per doctor"):
        seed.make_plan(replace(DEFAULT, slots=1000))

    def unexpected_db_access(*_args):
        pytest.fail("Dry-run accessed the database")

    monkeypatch.setattr(seed, "make_engine", unexpected_db_access)
    seed.main(["--as-of", "2027-01-01"])
    assert '"mode": "dry-run"' in capsys.readouterr().out
    with pytest.raises(ValueError, match="localhost|Compose"):
        seed.compose_destination("postgresql+psycopg://user@127.0.0.1:5432/elsewhere")


def test_database_round_trip_and_api_paths(platform_engine):
    settings = replace(DEFAULT, as_of=datetime.now(seed.DHAKA).date())
    plan = seed.make_plan(settings)
    password = "Aurore-Synthetic-QA-Only"
    doctor = plan.doctors[0]
    district = doctor.facility.locality.district

    with Session(platform_engine) as db, db.begin():
        address = db.scalar(text("SELECT host(inet_server_addr())"))
        with pytest.raises(ValueError, match="missing the local development marker"):
            seed.verify_local_database(db, address)
        # Provision the marker separately, in this disposable test database only.
        marker_sql = db.scalar(text("""
            SELECT format('COMMENT ON DATABASE %I IS %L', d.datname,
                          format('%s:%s:%s', CAST(:prefix AS text), c.system_identifier, d.oid))
              FROM pg_database d CROSS JOIN pg_control_system() c
             WHERE d.datname = current_database()
        """), {"prefix": seed.MARKER})
        db.execute(text(marker_sql))
        seed.verify_local_database(db, address)
        with pytest.raises(ValueError, match="missing the local development marker"):
            seed.verify_local_database(db, "192.0.2.1")

        # A conflicting expanded row discovered late rolls the earlier writes back.
        with pytest.raises(ValueError, match="conflicts with the generated identity"), db.begin_nested():
            area_id = db.scalar(text("""
                INSERT INTO aurore.localities (division, district, area_name)
                VALUES ('QA', 'QA', 'QA') RETURNING locality_id
            """))
            db.execute(text("""
                INSERT INTO aurore.facilities (facility_id, name, facility_type, locality_id, address)
                VALUES (:id, 'Conflicting QA identity', 'clinic', :area, 'QA')
            """), {"id": doctor.facility.id, "area": area_id})
            seed.write_dataset(db, plan, password)
        assert db.scalar(text("SELECT count(*) FROM public.user_account WHERE email LIKE :pattern"),
                         {"pattern": f"%@{seed.EMAIL_DOMAIN}"}) == 0
        first = seed.write_dataset(db, plan, password)
        assert first["public.patient_profile"] == 1000
        assert first["aurore.facilities"] == 320
        assert first["public.available_slots"] == 6000
        assert first["public.availability_slot"] == 6002
        assert db.scalar(text("SELECT name FROM public.demo_patients WHERE id = 'demo-alex'")) == "Alex Taylor"

    validation_file = Path(__file__).resolve().parents[2] / "docs" / "bangladesh-seed-validation.sql"
    sql = "\n".join(line for line in validation_file.read_text(encoding="utf-8").splitlines()
                    if not line.startswith("\\"))
    with platform_engine.connect() as connection, connection.connection.driver_connection.cursor() as cursor:
        cursor.execute(sql, prepare=False)
        results = []
        while True:
            if cursor.description:
                results.append(cursor.fetchall())
            if not cursor.nextset():
                break
    assert results == [
        [("0007",)], [(8, 64, 300, 320)], [(1000, 1600, 1600, 4, 2)],
        [("core", 6000, 1600), ("demo", 6000, 1600)], [], [], [], [],
    ]

    with TestClient(create_app(platform_engine), base_url="http://localhost", client=("127.0.0.1", 5123),
                    headers={"X-Aurore-Demo": "local"}) as client:
        def login(role, number):
            response = client.post("/api/auth/login", json={"email": seed.seed_email(role, number), "password": password})
            assert response.status_code == 200, response.text
            return {"Authorization": f"Bearer {response.json()['accessToken']}"}

        demo = client.get("/api/doctors", params={"district": district, "within_days": 3, "specialty_id": "general-medicine"})
        assert demo.status_code == 200, demo.text
        assert str(doctor.id) in {entry["id"] for entry in demo.json()["doctors"]}
        all_doctors = client.get("/api/doctors").json()["doctors"]
        assert sum(entry["name"].startswith(seed.LABEL) for entry in all_doctors) == 1600
        doctor_slots = client.get(f"/api/doctors/{doctor.id}/slots", params={"within_days": 3})
        assert doctor_slots.status_code == 200 and doctor_slots.json()
        facilities = client.get("/api/facilities", params={"district": district})
        assert facilities.status_code == 200, facilities.text
        selected = next(entry for entry in facilities.json() if entry["facilityId"] == str(doctor.facility.id))
        assert selected["isDemo"] and selected["services"]

        patient_headers = login("patient", 1)
        portal = client.get("/api/v2/doctors", params={"district": district}, headers=patient_headers)
        chosen = next(entry for entry in portal.json() if entry["doctorId"] == str(doctor.id))
        booked_id = chosen["openSlots"][0]["slotId"]
        booking = client.post("/api/v2/patient/appointments", headers=patient_headers, json={"slotId": booked_id})
        assert booking.status_code == 201, booking.text
        assert client.get("/api/v2/patient/timeline", headers=patient_headers).status_code == 200
        workspace = client.get("/api/v2/doctor/workspace", headers=login("doctor", 1))
        assert workspace.status_code == 200, workspace.text
        assert {item["patientId"] for item in workspace.json()["sharedPatients"]} == {str(seed.seed_id("patient", 1))}
        assert workspace.json()["consultations"]
        assert client.post("/api/auth/login", json={
            "email": seed.seed_email("patient", 3), "password": password,
        }).status_code == 401

    with Session(platform_engine) as db, db.begin():
        assert not any(seed.write_dataset(db, plan, password).values())
        assert db.scalar(text("SELECT status FROM public.appointment WHERE slot_id = :id"),
                         {"id": booked_id}) == "confirmed"
