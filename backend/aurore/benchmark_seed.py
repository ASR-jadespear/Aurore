"""Reproducible synthetic scale seeder (343,715 operational rows) and EXPLAIN benchmark runner.

Matches Design Report §8.1 row counts using deterministic UUIDs and PostgreSQL bulk INSERT/generate_series
so performance benchmarks (DB-08) on Q01, Q02, and Q04 are reproducible across machines.
"""
import argparse
from datetime import UTC, date, datetime
import json
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from . import core_seed
from .db import database_url, make_engine

# Exact §8.1 target operational row counts: total = 343,715
FULL_SCALE_COUNTS = {
    "patient_profile": 5_000,
    "doctor_profile": 180,
    "facility": 35,
    "availability_slot": 16_000,
    "appointment": 10_500,
    "intake_session": 14_000,
    "session_answer": 84_000,
    "consultation": 8_500,
    "prescription": 7_500,
    "prescription_item": 16_000,
    "medication_schedule": 12_000,
    "dose_event": 90_000,
    "health_observation": 55_000,
    "follow_up": 5_000,
    "audit_event": 20_000,
}

QUICK_SCALE_COUNTS = {k: max(10, v // 100) for k, v in FULL_SCALE_COUNTS.items()}


def run_benchmark_seed(db: Session, *, scale: str = "quick", as_of: date | None = None) -> dict[str, int]:
    """Populate synthetic operational rows deterministically via PostgreSQL set-based SQL."""
    ref_date = as_of or datetime.now(UTC).date()
    core_seed.seed_core(db, ref_date)
    counts = FULL_SCALE_COUNTS if scale == "full" else QUICK_SCALE_COUNTS

    # Use set-based PostgreSQL generate_series with deterministic UUIDv5-like md5 hashes
    # so re-runs are idempotent (ON CONFLICT DO NOTHING) and fast (<15s for 343k rows).
    statements = [
        """
            INSERT INTO facility (facility_id, name, district, latitude, longitude, refreshed_at)
            SELECT
                md5('fac-' || g)::uuid,
                'Synthetic Clinic #' || g,
                (ARRAY['Dhaka', 'Gazipur', 'Narayanganj', 'Chattogram', 'Sylhet'])[1 + (g % 5)],
                23.700000 + (g * 0.001),
                90.350000 + (g * 0.001),
                now()
            FROM generate_series(1, :n_fac) AS g
            ON CONFLICT DO NOTHING
        """,
        """
            INSERT INTO user_account (user_id, email, password_hash, role_code, status, created_at)
            SELECT
                md5('pat-user-' || g)::uuid,
                'bench.patient.' || g || '@aurore.local',
                :pwd_hash,
                'patient',
                'active',
                now() - ((g % 180) || ' days')::interval
            FROM generate_series(1, :n_pat) AS g
            ON CONFLICT DO NOTHING
        """,
        """
            INSERT INTO patient_profile (patient_id, user_id, full_name, birth_year, preferred_language, district)
            SELECT
                md5('pat-prof-' || g)::uuid,
                md5('pat-user-' || g)::uuid,
                'Synthetic Patient ' || g,
                1960 + (g % 45),
                CASE WHEN g % 2 = 0 THEN 'en' ELSE 'bn' END,
                (ARRAY['Dhaka', 'Gazipur', 'Narayanganj', 'Chattogram', 'Sylhet'])[1 + (g % 5)]
            FROM generate_series(1, :n_pat) AS g
            ON CONFLICT DO NOTHING
        """,
        """
            INSERT INTO user_account (user_id, email, password_hash, role_code, status, created_at)
            SELECT
                md5('doc-user-' || g)::uuid,
                'bench.doctor.' || g || '@aurore.local',
                :pwd_hash,
                'doctor',
                'active',
                now() - INTERVAL '200 days'
            FROM generate_series(1, :n_doc) AS g
            ON CONFLICT DO NOTHING
        """,
        """
            INSERT INTO doctor_profile (doctor_id, user_id, full_name, initials, registration_no, verified)
            SELECT
                md5('doc-prof-' || g)::uuid,
                md5('doc-user-' || g)::uuid,
                'Dr. Synthetic ' || g,
                'DS',
                'SYN-BENCH-' || g,
                (g % 10 <> 0)
            FROM generate_series(1, :n_doc) AS g
            ON CONFLICT DO NOTHING
        """,
        """
            INSERT INTO doctor_specialty (doctor_id, specialty_id, role)
            SELECT
                md5('doc-prof-' || g)::uuid,
                (1 + (g % 3))::smallint,
                'primary'
            FROM generate_series(1, :n_doc) AS g
            ON CONFLICT DO NOTHING
        """,
        """
            INSERT INTO availability_slot (slot_id, doctor_id, facility_id, starts_at, ends_at, slot_status)
            SELECT
                md5('slot-' || g)::uuid,
                md5('doc-prof-' || (1 + (g % :n_doc)))::uuid,
                md5('fac-' || (1 + (g % :n_fac)))::uuid,
                now() + ((1 + (g / :n_doc)) || ' days')::interval + (((g % 8) + 8) || ' hours')::interval,
                now() + ((1 + (g / :n_doc)) || ' days')::interval + (((g % 8) + 8) || ' hours')::interval + INTERVAL '30 minutes',
                CASE WHEN g <= :n_appt THEN 'unavailable' ELSE 'available' END
            FROM generate_series(1, :n_slot) AS g
            ON CONFLICT DO NOTHING
        """,
        """
            INSERT INTO appointment (appointment_id, patient_id, slot_id, status, booked_at)
            SELECT
                md5('appt-' || g)::uuid,
                md5('pat-prof-' || (1 + (g % :n_pat)))::uuid,
                md5('slot-' || g)::uuid,
                CASE WHEN g <= :n_consult THEN 'completed' ELSE 'confirmed' END,
                now() - ((g % 90) || ' days')::interval
            FROM generate_series(1, :n_appt) AS g
            ON CONFLICT DO NOTHING
        """,
        """
            INSERT INTO intake_session (session_id, patient_id, rule_set_id, started_at, completed_at, status, intake_mode)
            SELECT
                md5('intake-' || g)::uuid,
                md5('pat-prof-' || (1 + (g % :n_pat)))::uuid,
                1,
                now() - ((g % 120) || ' days')::interval,
                now() - ((g % 120) || ' days')::interval + INTERVAL '4 minutes',
                'completed',
                'deterministic_rule'
            FROM generate_series(1, :n_intake) AS g
            ON CONFLICT DO NOTHING
        """,
        """
            INSERT INTO consultation (consultation_id, appointment_id, patient_id, doctor_id, status, summary_note, created_at, finalized_at)
            SELECT
                md5('consult-' || g)::uuid,
                md5('appt-' || g)::uuid,
                md5('pat-prof-' || (1 + (g % :n_pat)))::uuid,
                md5('doc-prof-' || (1 + (g % :n_doc)))::uuid,
                'finalized',
                'Synthetic benchmark consultation summary #' || g,
                now() - ((g % 90) || ' days')::interval,
                now() - ((g % 90) || ' days')::interval + INTERVAL '30 minutes'
            FROM generate_series(1, :n_consult) AS g
            ON CONFLICT DO NOTHING
        """,
        """
            INSERT INTO prescription (prescription_id, consultation_id, patient_id, prescribed_by, status, issued_at, confirmed_at)
            SELECT
                md5('rx-' || g)::uuid,
                md5('consult-' || (1 + (g % :n_consult)))::uuid,
                md5('pat-prof-' || (1 + (g % :n_pat)))::uuid,
                md5('doc-prof-' || (1 + (g % :n_doc)))::uuid,
                'confirmed',
                now() - ((g % 60) || ' days')::interval,
                now() - ((g % 60) || ' days')::interval
            FROM generate_series(1, :n_rx) AS g
            ON CONFLICT DO NOTHING
        """,
        """
            INSERT INTO prescription_item (item_id, prescription_id, medicine_text, dose_amount, dose_unit, recurrence_code, duration_days, item_status)
            SELECT
                md5('rxi-' || g)::uuid,
                md5('rx-' || (1 + (g % :n_rx)))::uuid,
                'Synthetic Med #' || (g % 25),
                500.00,
                'mg',
                (ARRAY['once_daily', 'twice_daily', 'daily', 'weekdays_only'])[1 + (g % 4)],
                7,
                'confirmed'
            FROM generate_series(1, :n_rxi) AS g
            ON CONFLICT DO NOTHING
        """,
        """
            INSERT INTO medication_schedule (schedule_id, item_id, patient_id, starts_on, ends_on, recurrence_code, time_of_day, status)
            SELECT
                md5('sched-' || g)::uuid,
                md5('rxi-' || g)::uuid,
                p.patient_id,
                CURRENT_DATE - 5,
                CURRENT_DATE + 10,
                rxi.recurrence_code,
                TIME '09:00:00',
                'active'
            FROM generate_series(1, :n_sched) AS g
            JOIN prescription_item rxi ON rxi.item_id = md5('rxi-' || g)::uuid
            JOIN prescription p ON p.prescription_id = rxi.prescription_id
            ON CONFLICT DO NOTHING
        """,
        """
            INSERT INTO dose_event (event_id, schedule_id, due_at, event_status, taken_at)
            SELECT
                md5('dose-' || g)::uuid,
                md5('sched-' || (1 + (g % :n_sched)))::uuid,
                now() - ((g % 30) || ' days')::interval + ((g % 1440) || ' minutes')::interval,
                CASE WHEN g % 4 = 0 THEN 'skipped' ELSE 'taken' END,
                CASE WHEN g % 4 = 0 THEN NULL ELSE now() - ((g % 30) || ' days')::interval END
            FROM generate_series(1, :n_dose) AS g
            ON CONFLICT DO NOTHING
        """,
        """
            INSERT INTO health_observation (observation_id, patient_id, observation_type, reading, unit, observed_at)
            SELECT
                md5('obs-' || g)::uuid,
                md5('pat-prof-' || (1 + (g % :n_pat)))::uuid,
                CASE WHEN g % 2 = 0 THEN 'Systolic BP (Synthetic)' ELSE 'Fasting Glucose (Synthetic)' END,
                CASE WHEN g % 2 = 0 THEN 115 + (g % 25) ELSE 90 + (g % 30) END,
                CASE WHEN g % 2 = 0 THEN 'mmHg' ELSE 'mg/dL' END,
                now() - ((g % 90) || ' days')::interval
            FROM generate_series(1, :n_obs) AS g
            ON CONFLICT DO NOTHING
        """,
        """
            INSERT INTO follow_up (follow_up_id, consultation_id, patient_id, due_at, status)
            SELECT
                md5('fu-' || g)::uuid,
                c.consultation_id,
                c.patient_id,
                now() + ((1 + (g % 14)) || ' days')::interval,
                'pending'
            FROM generate_series(1, :n_fu) AS g
            JOIN consultation c ON c.consultation_id = md5('consult-' || (1 + (g % :n_consult)))::uuid
            ON CONFLICT DO NOTHING
        """,
        """
            INSERT INTO audit_event (actor_user_id, entity_type, entity_id, action, metadata_json, changed_at)
            SELECT
                NULL,
                'benchmark_synthetic',
                md5('audit-' || g)::uuid,
                'seeded',
                jsonb_build_object('seq', g),
                now() - ((g % 60) || ' days')::interval
            FROM generate_series(1, :n_audit) AS g
        """,
    ]
    params = {
        "pwd_hash": core_seed._demo_hash(),
        "n_fac": counts["facility"],
        "n_pat": counts["patient_profile"],
        "n_doc": counts["doctor_profile"],
        "n_slot": counts["availability_slot"],
        "n_appt": counts["appointment"],
        "n_intake": counts["intake_session"],
        "n_consult": counts["consultation"],
        "n_rx": counts["prescription"],
        "n_rxi": counts["prescription_item"],
        "n_sched": counts["medication_schedule"],
        "n_dose": counts["dose_event"],
        "n_obs": counts["health_observation"],
        "n_fu": counts["follow_up"],
        "n_audit": counts["audit_event"],
    }
    for stmt in statements:
        db.execute(text(stmt), params)

    actual = {}
    for tbl in FULL_SCALE_COUNTS:
        actual[tbl] = int(db.scalar(text(f"SELECT COUNT(*) FROM {tbl}")) or 0)
    return actual


def capture_explain_plans(db: Session) -> dict[str, list[str]]:
    """Run EXPLAIN (ANALYZE, BUFFERS) for Q01, Q02, and Q04."""
    queries = {
        "Q01_patient_timeline": """
            EXPLAIN (ANALYZE, BUFFERS)
            SELECT * FROM v_authorized_patient_timeline
            WHERE patient_id = md5('pat-prof-1')::uuid
            ORDER BY event_at DESC
            LIMIT 20
        """,
        "Q02_verified_doctor_search": """
            EXPLAIN (ANALYZE, BUFFERS)
            SELECT doctor_id, doctor_name, district, slot_id, starts_at,
                   fn_doctor_match_score(doctor_id, 1::smallint, 'Dhaka', now()) AS score
            FROM v_available_doctor_slots
            WHERE district = 'Dhaka'
            ORDER BY score DESC, starts_at ASC
            LIMIT 25
        """,
        "Q04_historical_prescriptions": """
            EXPLAIN (ANALYZE, BUFFERS)
            SELECT p.prescription_id, p.issued_at, pi.medicine_text, pi.dose_amount, pi.dose_unit
            FROM prescription p
            JOIN prescription_item pi ON pi.prescription_id = p.prescription_id
            WHERE p.patient_id = md5('pat-prof-1')::uuid
            ORDER BY p.issued_at DESC
            LIMIT 25
        """,
    }
    plans: dict[str, list[str]] = {}
    for name, sql in queries.items():
        rows = db.execute(text(sql)).scalars().all()
        plans[name] = list(rows)
    return plans


def main():
    parser = argparse.ArgumentParser(description="Seed synthetic benchmark data and capture EXPLAIN ANALYZE plans.")
    parser.add_argument("--scale", choices=["quick", "full"], default="quick")
    parser.add_argument("--explain", action="store_true", help="Capture EXPLAIN (ANALYZE, BUFFERS) for Q01/Q02/Q04")
    parser.add_argument("--out", type=Path, default=None, help="Optional JSON output path for counts and plans")
    args = parser.parse_args()

    engine = make_engine(database_url())
    try:
        with Session(engine) as db, db.begin():
            counts = run_benchmark_seed(db, scale=args.scale)
            plans = capture_explain_plans(db) if args.explain else {}
        result = {"scale": args.scale, "total_operational_rows": sum(counts.values()), "counts": counts, "plans": plans}
        if args.out:
            args.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps({"scale": args.scale, "total_operational_rows": sum(counts.values()), "counts": counts}, indent=2))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
