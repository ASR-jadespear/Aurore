"""plpgsql functions, transaction procedures, triggers, views, and rls

Revision ID: 0005
Revises: 0004
"""
from alembic import op


revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    # ── 1. PL/pgSQL Functions (FN-01..FN-03) ─────────────────────────────────
    op.execute(
        """
        CREATE OR REPLACE FUNCTION fn_next_due_at(
            p_schedule_id UUID,
            p_as_of TIMESTAMPTZ DEFAULT now()
        ) RETURNS TIMESTAMPTZ
        LANGUAGE plpgsql
        STABLE
        AS $$
        DECLARE
            v_sched RECORD;
            v_as_of_date DATE;
            v_candidate_date DATE;
            v_candidate_ts TIMESTAMPTZ;
        BEGIN
            SELECT schedule_id, starts_on, ends_on, recurrence_code, time_of_day, status
            INTO v_sched
            FROM medication_schedule
            WHERE schedule_id = p_schedule_id;

            IF NOT FOUND OR v_sched.status <> 'active' OR v_sched.recurrence_code = 'as_needed' THEN
                RETURN NULL;
            END IF;

            v_as_of_date := (p_as_of AT TIME ZONE 'UTC')::date;
            v_candidate_date := GREATEST(v_sched.starts_on, v_as_of_date);
            v_candidate_ts := (v_candidate_date::timestamp + v_sched.time_of_day) AT TIME ZONE 'UTC';

            IF v_candidate_ts <= p_as_of THEN
                IF v_sched.recurrence_code = 'twice_daily' AND (v_candidate_ts + INTERVAL '12 hours') > p_as_of THEN
                    v_candidate_ts := v_candidate_ts + INTERVAL '12 hours';
                ELSIF v_sched.recurrence_code = 'thrice_daily' AND (v_candidate_ts + INTERVAL '8 hours') > p_as_of THEN
                    v_candidate_ts := v_candidate_ts + INTERVAL '8 hours';
                ELSIF v_sched.recurrence_code = 'thrice_daily' AND (v_candidate_ts + INTERVAL '16 hours') > p_as_of THEN
                    v_candidate_ts := v_candidate_ts + INTERVAL '16 hours';
                ELSE
                    v_candidate_date := v_candidate_date + 1;
                    v_candidate_ts := (v_candidate_date::timestamp + v_sched.time_of_day) AT TIME ZONE 'UTC';
                END IF;
            END IF;

            IF v_sched.recurrence_code = 'weekdays_only' THEN
                WHILE EXTRACT(ISODOW FROM v_candidate_date) IN (6, 7) LOOP
                    v_candidate_date := v_candidate_date + 1;
                END LOOP;
                v_candidate_ts := (v_candidate_date::timestamp + v_sched.time_of_day) AT TIME ZONE 'UTC';
            END IF;

            IF v_sched.ends_on IS NOT NULL AND (v_candidate_ts AT TIME ZONE 'UTC')::date > v_sched.ends_on THEN
                RETURN NULL;
            END IF;

            RETURN v_candidate_ts;
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION fn_recorded_adherence(
            p_patient_id UUID,
            p_start_at TIMESTAMPTZ,
            p_end_at TIMESTAMPTZ
        ) RETURNS NUMERIC(5,2)
        LANGUAGE sql
        STABLE
        AS $$
            SELECT ROUND(
                (COUNT(*) FILTER (WHERE de.event_status = 'taken')) * 100.0
                / NULLIF(COUNT(*), 0),
                2
            )::NUMERIC(5,2)
            FROM dose_event de
            JOIN medication_schedule ms ON ms.schedule_id = de.schedule_id
            WHERE ms.patient_id = p_patient_id
              AND de.due_at >= p_start_at
              AND de.due_at <= p_end_at;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION fn_doctor_match_score(
            p_doctor_id UUID,
            p_category_id SMALLINT DEFAULT NULL,
            p_district TEXT DEFAULT NULL,
            p_preferred_time TIMESTAMPTZ DEFAULT NULL
        ) RETURNS NUMERIC(6,2)
        LANGUAGE plpgsql
        STABLE
        AS $$
        DECLARE
            v_verified BOOLEAN;
            v_specialty_pts NUMERIC(6,2) := 0;
            v_slot_count INT := 0;
            v_earliest_slot TIMESTAMPTZ;
            v_availability_pts NUMERIC(6,2) := 0;
            v_district_pts NUMERIC(6,2) := 0;
            v_ref_time TIMESTAMPTZ := COALESCE(p_preferred_time, now());
        BEGIN
            SELECT verified INTO v_verified
            FROM doctor_profile
            WHERE doctor_id = p_doctor_id;

            IF NOT FOUND OR v_verified IS NOT TRUE THEN
                RETURN 0.00;
            END IF;

            IF p_category_id IS NOT NULL THEN
                SELECT COALESCE(MAX(
                    CASE ds.role
                        WHEN 'primary' THEN 50
                        WHEN 'additional' THEN 30
                        ELSE 0
                    END
                ), 0)
                INTO v_specialty_pts
                FROM doctor_specialty ds
                JOIN category_specialty cs ON cs.specialty_id = ds.specialty_id
                WHERE ds.doctor_id = p_doctor_id
                  AND cs.category_id = p_category_id;
            END IF;

            SELECT COUNT(*), MIN(s.starts_at)
            INTO v_slot_count, v_earliest_slot
            FROM availability_slot s
            LEFT JOIN appointment a ON a.slot_id = s.slot_id AND a.status = 'confirmed'
            WHERE s.doctor_id = p_doctor_id
              AND s.slot_status = 'available'
              AND s.starts_at > v_ref_time
              AND a.appointment_id IS NULL;

            IF v_slot_count = 0 THEN
                RETURN 0.00;
            END IF;

            v_availability_pts := LEAST(v_slot_count * 5, 20)
                + CASE WHEN v_earliest_slot <= (v_ref_time + INTERVAL '3 days') THEN 10 ELSE 0 END;

            IF p_district IS NOT NULL AND EXISTS (
                SELECT 1
                FROM availability_slot s
                JOIN facility f ON f.facility_id = s.facility_id
                WHERE s.doctor_id = p_doctor_id
                  AND s.slot_status = 'available'
                  AND s.starts_at > v_ref_time
                  AND f.district = p_district
            ) THEN
                v_district_pts := 20;
            END IF;

            RETURN (v_specialty_pts + v_availability_pts + v_district_pts)::NUMERIC(6,2);
        END;
        $$;
        """
    )

    # ── 2. Triggers (TR-01..TR-04 + session_answer validation) ───────────────
    op.execute(
        """
        CREATE OR REPLACE FUNCTION trg_fn_medication_schedule_validate()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        AS $$
        DECLARE
            v_prescription_patient UUID;
        BEGIN
            SELECT p.patient_id
            INTO v_prescription_patient
            FROM prescription_item pi
            JOIN prescription p ON p.prescription_id = pi.prescription_id
            WHERE pi.item_id = NEW.item_id;

            IF NOT FOUND THEN
                RAISE EXCEPTION USING
                    ERRCODE = '23503',
                    MESSAGE = 'Medication schedule references a missing prescription item';
            END IF;

            IF v_prescription_patient <> NEW.patient_id THEN
                RAISE EXCEPTION USING
                    ERRCODE = '23514',
                    MESSAGE = 'Medication schedule patient_id must match parent prescription patient_id';
            END IF;

            IF NEW.ends_on IS NOT NULL AND NEW.ends_on < NEW.starts_on THEN
                RAISE EXCEPTION USING
                    ERRCODE = '23514',
                    MESSAGE = 'Schedule end date cannot precede start date';
            END IF;

            IF TG_OP = 'UPDATE' AND OLD.status IN ('completed', 'cancelled') AND NEW.status = 'active' THEN
                RAISE EXCEPTION USING
                    ERRCODE = 'P0001',
                    MESSAGE = 'Cannot reactivate a completed or cancelled medication schedule';
            END IF;

            RETURN NEW;
        END;
        $$;

        CREATE TRIGGER tr_medication_schedule_validate
        BEFORE INSERT OR UPDATE ON medication_schedule
        FOR EACH ROW
        EXECUTE FUNCTION trg_fn_medication_schedule_validate();
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION trg_fn_prescription_item_audit()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        AS $$
        DECLARE
            v_actor UUID;
        BEGIN
            v_actor := NULLIF(current_setting('app.current_user_id', true), '')::uuid;
            INSERT INTO audit_event (actor_user_id, entity_type, entity_id, action, metadata_json)
            VALUES (
                v_actor,
                'prescription_item',
                NEW.item_id,
                'item_updated',
                jsonb_build_object(
                    'old_status', OLD.item_status,
                    'new_status', NEW.item_status,
                    'old_recurrence', OLD.recurrence_code,
                    'new_recurrence', NEW.recurrence_code,
                    'old_dose_amount', OLD.dose_amount,
                    'new_dose_amount', NEW.dose_amount
                )
            );
            RETURN NEW;
        END;
        $$;

        CREATE TRIGGER tr_prescription_item_audit
        AFTER UPDATE ON prescription_item
        FOR EACH ROW
        EXECUTE FUNCTION trg_fn_prescription_item_audit();
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION trg_fn_health_observation_daily_summary()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        AS $$
        BEGIN
            INSERT INTO observation_daily_summary (
                patient_id, observation_type, unit, summary_date,
                reading_count, sum_reading, min_reading, max_reading, avg_reading
            )
            SELECT
                ins.patient_id,
                ins.observation_type,
                ins.unit,
                (ins.observed_at AT TIME ZONE 'UTC')::date AS summary_date,
                COUNT(*)::INT AS reading_count,
                SUM(ins.reading)::NUMERIC(16,3) AS sum_reading,
                MIN(ins.reading)::NUMERIC(12,3) AS min_reading,
                MAX(ins.reading)::NUMERIC(12,3) AS max_reading,
                ROUND(AVG(ins.reading), 3)::NUMERIC(12,3) AS avg_reading
            FROM inserted_rows ins
            GROUP BY ins.patient_id, ins.observation_type, ins.unit, (ins.observed_at AT TIME ZONE 'UTC')::date
            ON CONFLICT (patient_id, observation_type, unit, summary_date)
            DO UPDATE SET
                reading_count = observation_daily_summary.reading_count + EXCLUDED.reading_count,
                sum_reading = observation_daily_summary.sum_reading + EXCLUDED.sum_reading,
                min_reading = LEAST(observation_daily_summary.min_reading, EXCLUDED.min_reading),
                max_reading = GREATEST(observation_daily_summary.max_reading, EXCLUDED.max_reading),
                avg_reading = ROUND(
                    (observation_daily_summary.sum_reading + EXCLUDED.sum_reading)
                    / (observation_daily_summary.reading_count + EXCLUDED.reading_count),
                    3
                )::NUMERIC(12,3);

            RETURN NULL;
        END;
        $$;

        CREATE TRIGGER tr_health_observation_daily_summary
        AFTER INSERT ON health_observation
        REFERENCING NEW TABLE AS inserted_rows
        FOR EACH STATEMENT
        EXECUTE FUNCTION trg_fn_health_observation_daily_summary();
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION trg_fn_appointment_audit()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        AS $$
        DECLARE
            v_actor UUID;
        BEGIN
            IF OLD.status IS DISTINCT FROM NEW.status THEN
                v_actor := NULLIF(current_setting('app.current_user_id', true), '')::uuid;
                INSERT INTO audit_event (actor_user_id, entity_type, entity_id, action, metadata_json)
                VALUES (
                    v_actor,
                    'appointment',
                    NEW.appointment_id,
                    'status_changed',
                    jsonb_build_object(
                        'old_status', OLD.status,
                        'new_status', NEW.status,
                        'slot_id', NEW.slot_id
                    )
                );
            END IF;
            RETURN NEW;
        END;
        $$;

        CREATE TRIGGER tr_appointment_audit
        AFTER UPDATE ON appointment
        FOR EACH ROW
        EXECUTE FUNCTION trg_fn_appointment_audit();
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION trg_fn_session_answer_validate()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        AS $$
        DECLARE
            v_opt_question_id INT;
        BEGIN
            SELECT question_id INTO v_opt_question_id
            FROM question_option
            WHERE option_id = NEW.option_id;

            IF NOT FOUND OR v_opt_question_id <> NEW.question_id THEN
                RAISE EXCEPTION USING
                    ERRCODE = '23514',
                    MESSAGE = 'Selected option_id does not belong to the specified question_id';
            END IF;
            RETURN NEW;
        END;
        $$;

        CREATE TRIGGER tr_session_answer_validate
        BEFORE INSERT OR UPDATE ON session_answer
        FOR EACH ROW
        EXECUTE FUNCTION trg_fn_session_answer_validate();
        """
    )

    # ── 3. Transaction-Controlled Procedures (PR-01..PR-03) ──────────────────
    op.execute(
        """
        CREATE OR REPLACE PROCEDURE pr_reserve_appointment(
            p_patient_id UUID,
            p_slot_id UUID,
            p_actor_user_id UUID DEFAULT NULL
        )
        LANGUAGE plpgsql
        AS $$
        DECLARE
            v_slot RECORD;
            v_appt_id UUID := gen_random_uuid();
        BEGIN
            BEGIN
                SELECT slot_id, doctor_id, starts_at, slot_status
                INTO v_slot
                FROM availability_slot
                WHERE slot_id = p_slot_id
                FOR UPDATE;

                IF NOT FOUND THEN
                    RAISE EXCEPTION USING ERRCODE = 'P0002', MESSAGE = 'Availability slot not found';
                END IF;

                IF v_slot.slot_status <> 'available' THEN
                    RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'Availability slot is not available';
                END IF;

                IF v_slot.starts_at <= now() THEN
                    RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'Cannot reserve a slot in the past';
                END IF;

                IF EXISTS (
                    SELECT 1 FROM appointment
                    WHERE slot_id = p_slot_id AND status = 'confirmed'
                ) THEN
                    RAISE EXCEPTION USING ERRCODE = '23505', MESSAGE = 'Slot already has a confirmed appointment';
                END IF;

                INSERT INTO appointment (appointment_id, patient_id, slot_id, status, booked_at)
                VALUES (v_appt_id, p_patient_id, p_slot_id, 'confirmed', now());

                UPDATE availability_slot
                SET slot_status = 'unavailable'
                WHERE slot_id = p_slot_id;

                INSERT INTO audit_event (actor_user_id, entity_type, entity_id, action, metadata_json)
                VALUES (
                    p_actor_user_id,
                    'appointment',
                    v_appt_id,
                    'reserved',
                    jsonb_build_object('slot_id', p_slot_id, 'patient_id', p_patient_id)
                );
            EXCEPTION
                WHEN unique_violation THEN
                    RAISE EXCEPTION USING ERRCODE = '23505', MESSAGE = 'Slot was reserved concurrently by another transaction';
                WHEN foreign_key_violation THEN
                    RAISE EXCEPTION USING ERRCODE = '23503', MESSAGE = 'Invalid patient or slot reference for appointment booking';
                WHEN check_violation THEN
                    RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'Appointment reservation violated database check constraint';
            END;

            COMMIT;
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE PROCEDURE pr_confirm_prescription(
            p_prescription_id UUID,
            p_actor_id UUID
        )
        LANGUAGE plpgsql
        AS $$
        DECLARE
            v_rx RECORD;
            v_item_count INT;
            v_sched RECORD;
            v_day DATE;
            v_today DATE := (now() AT TIME ZONE 'UTC')::date;
        BEGIN
            BEGIN
                SELECT prescription_id, patient_id, status
                INTO v_rx
                FROM prescription
                WHERE prescription_id = p_prescription_id
                FOR UPDATE;

                IF NOT FOUND THEN
                    RAISE EXCEPTION USING ERRCODE = 'P0002', MESSAGE = 'Prescription not found';
                END IF;

                IF v_rx.status NOT IN ('draft', 'pending_confirmation') THEN
                    RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'Prescription is already confirmed or cancelled';
                END IF;

                SELECT COUNT(*) INTO v_item_count
                FROM prescription_item
                WHERE prescription_id = p_prescription_id;

                IF v_item_count = 0 THEN
                    RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'Cannot confirm a prescription with zero items';
                END IF;

                UPDATE prescription
                SET status = 'confirmed',
                    confirmed_at = now()
                WHERE prescription_id = p_prescription_id;

                UPDATE prescription_item
                SET item_status = 'confirmed'
                WHERE prescription_id = p_prescription_id
                  AND item_status = 'pending';

                INSERT INTO medication_schedule (
                    schedule_id, item_id, patient_id, starts_on, ends_on, recurrence_code, time_of_day, status
                )
                SELECT
                    gen_random_uuid(),
                    pi.item_id,
                    v_rx.patient_id,
                    v_today,
                    (v_today + (pi.duration_days - 1))::date,
                    pi.recurrence_code,
                    TIME '09:00:00',
                    'active'
                FROM prescription_item pi
                WHERE pi.prescription_id = p_prescription_id
                  AND pi.item_status = 'confirmed'
                  AND NOT EXISTS (
                      SELECT 1 FROM medication_schedule ms WHERE ms.item_id = pi.item_id
                  );

                -- Set-based bulk dose generation for regular daily schedules.
                INSERT INTO dose_event (event_id, schedule_id, due_at, event_status)
                SELECT
                    gen_random_uuid(),
                    ms.schedule_id,
                    ((gs::date)::timestamp + ms.time_of_day + slot_offset) AT TIME ZONE 'UTC',
                    'planned'
                FROM medication_schedule ms
                JOIN prescription_item pi ON pi.item_id = ms.item_id
                CROSS JOIN LATERAL generate_series(
                    ms.starts_on,
                    LEAST(COALESCE(ms.ends_on, ms.starts_on + 6), ms.starts_on + 6),
                    INTERVAL '1 day'
                ) AS gs
                CROSS JOIN LATERAL (
                    SELECT unnest(
                        CASE ms.recurrence_code
                            WHEN 'twice_daily' THEN ARRAY[INTERVAL '0 hours', INTERVAL '12 hours']
                            WHEN 'thrice_daily' THEN ARRAY[INTERVAL '0 hours', INTERVAL '8 hours', INTERVAL '16 hours']
                            ELSE ARRAY[INTERVAL '0 hours']
                        END
                    ) AS slot_offset
                ) offsets
                WHERE pi.prescription_id = p_prescription_id
                  AND ms.recurrence_code IN ('once_daily', 'twice_daily', 'thrice_daily', 'daily')
                ON CONFLICT (schedule_id, due_at) DO NOTHING;

                -- Bounded cursor for irregular weekday-only exception schedules (skips weekends).
                FOR v_sched IN
                    SELECT ms.schedule_id, ms.starts_on, COALESCE(ms.ends_on, ms.starts_on + 13) AS end_on, ms.time_of_day
                    FROM medication_schedule ms
                    JOIN prescription_item pi ON pi.item_id = ms.item_id
                    WHERE pi.prescription_id = p_prescription_id
                      AND ms.recurrence_code = 'weekdays_only'
                LOOP
                    v_day := v_sched.starts_on;
                    WHILE v_day <= LEAST(v_sched.end_on, v_sched.starts_on + 13) LOOP
                        IF EXTRACT(ISODOW FROM v_day) NOT IN (6, 7) THEN
                            INSERT INTO dose_event (event_id, schedule_id, due_at, event_status)
                            VALUES (
                                gen_random_uuid(),
                                v_sched.schedule_id,
                                (v_day::timestamp + v_sched.time_of_day) AT TIME ZONE 'UTC',
                                'planned'
                            )
                            ON CONFLICT (schedule_id, due_at) DO NOTHING;
                        END IF;
                        v_day := v_day + 1;
                    END LOOP;
                END LOOP;

                INSERT INTO audit_event (actor_user_id, entity_type, entity_id, action, metadata_json)
                VALUES (
                    p_actor_id,
                    'prescription',
                    p_prescription_id,
                    'confirmed',
                    jsonb_build_object('patient_id', v_rx.patient_id, 'item_count', v_item_count)
                );
            EXCEPTION
                WHEN unique_violation THEN
                    RAISE EXCEPTION USING ERRCODE = '23505', MESSAGE = 'Duplicate schedule or dose event during prescription confirmation';
                WHEN foreign_key_violation THEN
                    RAISE EXCEPTION USING ERRCODE = '23503', MESSAGE = 'Missing reference while confirming prescription';
                WHEN check_violation THEN
                    RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'Invalid dose or schedule state while confirming prescription';
            END;

            COMMIT;
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE PROCEDURE pr_finalize_consultation(
            p_consultation_id UUID,
            p_actor_id UUID
        )
        LANGUAGE plpgsql
        AS $$
        DECLARE
            v_consult RECORD;
            v_docs_confirmed INT := 0;
        BEGIN
            BEGIN
                SELECT consultation_id, appointment_id, patient_id, doctor_id, status
                INTO v_consult
                FROM consultation
                WHERE consultation_id = p_consultation_id
                FOR UPDATE;

                IF NOT FOUND THEN
                    RAISE EXCEPTION USING ERRCODE = 'P0002', MESSAGE = 'Consultation not found';
                END IF;

                IF v_consult.status <> 'open' THEN
                    RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'Consultation is not in open state';
                END IF;

                UPDATE consultation
                SET status = 'finalized',
                    finalized_at = now()
                WHERE consultation_id = p_consultation_id;

                UPDATE medical_document
                SET extraction_status = 'confirmed'
                WHERE consultation_id = p_consultation_id
                  AND extraction_status IN ('uploaded', 'pending_confirmation');
                GET DIAGNOSTICS v_docs_confirmed = ROW_COUNT;

                IF v_consult.appointment_id IS NOT NULL THEN
                    UPDATE appointment
                    SET status = 'completed'
                    WHERE appointment_id = v_consult.appointment_id
                      AND status = 'confirmed';
                END IF;

                INSERT INTO audit_event (actor_user_id, entity_type, entity_id, action, metadata_json)
                VALUES (
                    p_actor_id,
                    'consultation',
                    p_consultation_id,
                    'finalized',
                    jsonb_build_object(
                        'patient_id', v_consult.patient_id,
                        'doctor_id', v_consult.doctor_id,
                        'docs_confirmed', v_docs_confirmed
                    )
                );
            EXCEPTION
                WHEN foreign_key_violation THEN
                    RAISE EXCEPTION USING ERRCODE = '23503', MESSAGE = 'Invalid foreign key while finalizing consultation';
                WHEN check_violation THEN
                    RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'Invalid consultation or document status transition';
            END;

            COMMIT;
        END;
        $$;
        """
    )

    # ── 4. Six Reusable Reporting Views (V01..V06) ───────────────────────────
    op.execute(
        """
        CREATE OR REPLACE VIEW v_authorized_patient_timeline
        WITH (security_invoker = true) AS
        SELECT
            c.patient_id,
            c.consultation_id,
            c.doctor_id,
            dp.full_name AS doctor_name,
            c.status AS consultation_status,
            c.created_at AS event_at,
            COUNT(DISTINCT md.document_id) AS document_count,
            COUNT(DISTINCT pr.prescription_id) AS prescription_count,
            COUNT(DISTINCT fu.follow_up_id) AS follow_up_count
        FROM consultation c
        JOIN doctor_profile dp ON dp.doctor_id = c.doctor_id
        LEFT JOIN medical_document md ON md.consultation_id = c.consultation_id
        LEFT JOIN prescription pr ON pr.consultation_id = c.consultation_id
        LEFT JOIN follow_up fu ON fu.consultation_id = c.consultation_id
        GROUP BY c.patient_id, c.consultation_id, c.doctor_id, dp.full_name, c.status, c.created_at;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW v_due_medications
        WITH (security_invoker = true) AS
        SELECT
            ms.patient_id,
            ms.schedule_id,
            pi.item_id,
            pi.medicine_text,
            pi.dose_amount,
            pi.dose_unit,
            ms.recurrence_code,
            ms.status AS schedule_status,
            de.event_id,
            de.due_at,
            de.event_status,
            de.taken_at
        FROM medication_schedule ms
        JOIN prescription_item pi ON pi.item_id = ms.item_id
        JOIN dose_event de ON de.schedule_id = ms.schedule_id
        WHERE ms.status = 'active';
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW v_available_doctor_slots
        WITH (security_invoker = true) AS
        SELECT
            dp.doctor_id,
            dp.full_name AS doctor_name,
            dp.initials,
            dp.verified,
            s.slot_id,
            s.starts_at,
            s.ends_at,
            f.facility_id,
            f.name AS facility_name,
            f.district,
            sp.specialty_id,
            sp.name AS specialty_name,
            ds.role AS specialty_role
        FROM availability_slot s
        JOIN doctor_profile dp ON dp.doctor_id = s.doctor_id
        JOIN facility f ON f.facility_id = s.facility_id
        JOIN doctor_specialty ds ON ds.doctor_id = dp.doctor_id
        JOIN specialty sp ON sp.specialty_id = ds.specialty_id
        LEFT JOIN appointment a ON a.slot_id = s.slot_id AND a.status = 'confirmed'
        WHERE dp.verified = true
          AND s.slot_status = 'available'
          AND s.starts_at > now()
          AND a.appointment_id IS NULL;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW v_monthly_consultation_counts AS
        SELECT
            DATE_TRUNC('month', c.created_at)::date AS month_start,
            COALESCE(f.district, 'Direct') AS district,
            COALESCE(f.name, 'Direct Consultation') AS facility_name,
            COUNT(*)::BIGINT AS consultation_count
        FROM consultation c
        LEFT JOIN appointment a ON a.appointment_id = c.appointment_id
        LEFT JOIN availability_slot s ON s.slot_id = a.slot_id
        LEFT JOIN facility f ON f.facility_id = s.facility_id
        GROUP BY DATE_TRUNC('month', c.created_at)::date, COALESCE(f.district, 'Direct'), COALESCE(f.name, 'Direct Consultation');
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW v_followup_overview
        WITH (security_invoker = true) AS
        SELECT
            fu.follow_up_id,
            fu.patient_id,
            fu.consultation_id,
            c.doctor_id,
            dp.full_name AS doctor_name,
            fu.due_at,
            fu.status,
            (fu.status = 'pending' AND fu.due_at < now()) AS is_overdue
        FROM follow_up fu
        JOIN consultation c ON c.consultation_id = fu.consultation_id
        JOIN doctor_profile dp ON dp.doctor_id = c.doctor_id;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW v_adherence_by_schedule AS
        SELECT
            ms.recurrence_code,
            COUNT(de.event_id)::BIGINT AS total_events,
            COUNT(de.event_id) FILTER (WHERE de.event_status = 'taken')::BIGINT AS taken_events,
            ROUND(
                (COUNT(de.event_id) FILTER (WHERE de.event_status = 'taken')) * 100.0
                / NULLIF(COUNT(de.event_id), 0),
                2
            )::NUMERIC(5,2) AS adherence_pct
        FROM medication_schedule ms
        JOIN dose_event de ON de.schedule_id = ms.schedule_id
        GROUP BY ms.recurrence_code;
        """
    )

    # ── 5. Four Database Roles & Row-Level Security (DB-17) ──────────────────
    op.execute(
        """
        DO $$
        DECLARE
            v_role TEXT;
        BEGIN
            FOREACH v_role IN ARRAY ARRAY['aurore_patient_db', 'aurore_doctor_db', 'aurore_admin_db', 'aurore_report_db']
            LOOP
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = v_role) THEN
                    EXECUTE format(
                        'CREATE ROLE %I WITH LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS',
                        v_role, 'aurore_role_local'
                    );
                END IF;
                EXECUTE format('GRANT %I TO CURRENT_USER', v_role);
            END LOOP;
        END $$;
        """
    )

    # Grant schema-scoped privileges dynamically so temporary test schemas in pytest work identically to public.
    op.execute(
        """
        DO $$
        DECLARE
            v_schema TEXT := current_schema();
        BEGIN
            EXECUTE format('GRANT USAGE ON SCHEMA %I TO aurore_patient_db, aurore_doctor_db, aurore_admin_db, aurore_report_db', v_schema);
            EXECUTE format('GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA %I TO aurore_patient_db, aurore_doctor_db, aurore_admin_db', v_schema);
            EXECUTE format('GRANT EXECUTE ON ALL PROCEDURES IN SCHEMA %I TO aurore_patient_db, aurore_doctor_db, aurore_admin_db', v_schema);
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA %I FROM aurore_patient_db, aurore_doctor_db, aurore_admin_db, aurore_report_db', v_schema);

            -- Public curated directory & knowledge read access for patient/doctor/admin
            EXECUTE format(
                'GRANT SELECT ON %I.specialty, %I.doctor_specialty, %I.facility, %I.doctor_profile, '
                '%I.availability_slot, %I.complaint_category, %I.symptom, %I.condition_group, '
                '%I.knowledge_source, %I.condition_symptom, %I.care_category, %I.category_specialty, '
                '%I.question, %I.question_option, %I.rule_set, %I.decision_rule '
                'TO aurore_patient_db, aurore_doctor_db, aurore_admin_db',
                v_schema, v_schema, v_schema, v_schema, v_schema, v_schema, v_schema, v_schema,
                v_schema, v_schema, v_schema, v_schema, v_schema, v_schema, v_schema, v_schema
            );

            -- Patient privileges
            EXECUTE format(
                'GRANT SELECT, INSERT, UPDATE ON %I.patient_profile, %I.intake_session, %I.session_answer, '
                '%I.referral_result, %I.appointment, %I.medical_document, %I.health_observation, '
                '%I.observation_daily_summary, %I.dose_event, %I.record_access_grant TO aurore_patient_db',
                v_schema, v_schema, v_schema, v_schema, v_schema, v_schema, v_schema, v_schema, v_schema, v_schema
            );
            EXECUTE format(
                'GRANT SELECT ON %I.consultation, %I.prescription, %I.prescription_item, %I.medication_schedule, %I.follow_up TO aurore_patient_db',
                v_schema, v_schema, v_schema, v_schema, v_schema
            );
            EXECUTE format('GRANT UPDATE (slot_status) ON %I.availability_slot TO aurore_patient_db', v_schema);
            EXECUTE format('GRANT INSERT ON %I.audit_event TO aurore_patient_db', v_schema);
            EXECUTE format('GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA %I TO aurore_patient_db, aurore_doctor_db, aurore_admin_db', v_schema);
            EXECUTE format(
                'GRANT SELECT ON %I.v_authorized_patient_timeline, %I.v_due_medications, %I.v_available_doctor_slots, %I.v_followup_overview TO aurore_patient_db',
                v_schema, v_schema, v_schema, v_schema
            );

            -- Doctor privileges (RLS restricts patient clinical data to active grants or own consultations)
            EXECUTE format(
                'GRANT SELECT ON %I.patient_profile, %I.intake_session, %I.session_answer, %I.referral_result, '
                '%I.appointment, %I.health_observation, %I.observation_daily_summary, %I.record_access_grant TO aurore_doctor_db',
                v_schema, v_schema, v_schema, v_schema, v_schema, v_schema, v_schema, v_schema
            );
            EXECUTE format(
                'GRANT SELECT, INSERT, UPDATE ON %I.availability_slot, %I.consultation, %I.medical_document, '
                '%I.prescription, %I.prescription_item, %I.medication_schedule, %I.dose_event, %I.follow_up TO aurore_doctor_db',
                v_schema, v_schema, v_schema, v_schema, v_schema, v_schema, v_schema, v_schema, v_schema
            );
            EXECUTE format('GRANT UPDATE (status) ON %I.appointment TO aurore_doctor_db', v_schema);
            EXECUTE format('GRANT INSERT ON %I.audit_event TO aurore_doctor_db', v_schema);
            EXECUTE format(
                'GRANT SELECT ON %I.v_authorized_patient_timeline, %I.v_due_medications, %I.v_available_doctor_slots, %I.v_followup_overview TO aurore_doctor_db',
                v_schema, v_schema, v_schema, v_schema
            );

            -- Admin privileges (directory, user accounts, rules, audit metadata; NO direct clinical notes/observations)
            EXECUTE format(
                'GRANT SELECT, INSERT, UPDATE ON %I.user_account, %I.doctor_profile, %I.specialty, %I.doctor_specialty, '
                '%I.facility, %I.complaint_category, %I.symptom, %I.condition_group, %I.knowledge_source, '
                '%I.condition_symptom, %I.care_category, %I.category_specialty, %I.question, %I.question_option, '
                '%I.rule_set, %I.decision_rule TO aurore_admin_db',
                v_schema, v_schema, v_schema, v_schema, v_schema, v_schema, v_schema, v_schema,
                v_schema, v_schema, v_schema, v_schema, v_schema, v_schema, v_schema, v_schema, v_schema
            );
            EXECUTE format('GRANT SELECT, INSERT ON %I.audit_event TO aurore_admin_db', v_schema);
            EXECUTE format(
                'GRANT SELECT ON %I.v_available_doctor_slots, %I.v_monthly_consultation_counts, %I.v_adherence_by_schedule TO aurore_admin_db',
                v_schema, v_schema, v_schema
            );

            -- Report privileges (aggregated non-identifiable reporting views ONLY)
            EXECUTE format(
                'GRANT SELECT ON %I.v_monthly_consultation_counts, %I.v_adherence_by_schedule TO aurore_report_db',
                v_schema, v_schema
            );
        END $$;
        """
    )

    # Enable Row-Level Security on patient/clinical tables
    rls_tables = (
        "patient_profile",
        "intake_session",
        "session_answer",
        "referral_result",
        "appointment",
        "consultation",
        "medical_document",
        "prescription",
        "prescription_item",
        "medication_schedule",
        "dose_event",
        "health_observation",
        "observation_daily_summary",
        "follow_up",
        "record_access_grant",
    )
    for table_name in rls_tables:
        op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")

    # Patient & Doctor RLS policies (based on current_setting('app.current_user_id', true))
    op.execute(
        """
        CREATE POLICY pol_patient_profile_self ON patient_profile
        USING (
            user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            OR EXISTS (
                SELECT 1
                FROM record_access_grant g
                JOIN doctor_profile dp ON dp.doctor_id = g.doctor_id
                WHERE g.patient_id = patient_profile.patient_id
                  AND dp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                  AND g.revoked_at IS NULL
                  AND (g.valid_until IS NULL OR g.valid_until > now())
            )
        )
        WITH CHECK (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid);
        """
    )

    # Tables owned directly by patient_id (readable by own patient or doctor with active grant)
    patient_or_granted_doctor_tables = (
        "intake_session",
        "medical_document",
        "health_observation",
        "observation_daily_summary",
    )
    for tbl in patient_or_granted_doctor_tables:
        op.execute(
            f"""
            CREATE POLICY pol_{tbl}_access ON {tbl}
            USING (
                EXISTS (
                    SELECT 1 FROM patient_profile pp
                    WHERE pp.patient_id = {tbl}.patient_id
                      AND pp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                )
                OR EXISTS (
                    SELECT 1 FROM record_access_grant g
                    JOIN doctor_profile dp ON dp.doctor_id = g.doctor_id
                    WHERE g.patient_id = {tbl}.patient_id
                      AND dp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                      AND g.revoked_at IS NULL
                      AND (g.valid_until IS NULL OR g.valid_until > now())
                )
            )
            WITH CHECK (
                EXISTS (
                    SELECT 1 FROM patient_profile pp
                    WHERE pp.patient_id = {tbl}.patient_id
                      AND pp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                )
                OR EXISTS (
                    SELECT 1 FROM record_access_grant g
                    JOIN doctor_profile dp ON dp.doctor_id = g.doctor_id
                    WHERE g.patient_id = {tbl}.patient_id
                      AND dp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                      AND g.revoked_at IS NULL
                      AND (g.valid_until IS NULL OR g.valid_until > now())
                )
            );
            """
        )

    for tbl in ("session_answer", "referral_result"):
        op.execute(
            f"""
            CREATE POLICY pol_{tbl}_access ON {tbl}
            USING (
                EXISTS (
                    SELECT 1 FROM intake_session s
                    JOIN patient_profile pp ON pp.patient_id = s.patient_id
                    WHERE s.session_id = {tbl}.session_id
                      AND pp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                )
                OR EXISTS (
                    SELECT 1 FROM intake_session s
                    JOIN record_access_grant g ON g.patient_id = s.patient_id
                    JOIN doctor_profile dp ON dp.doctor_id = g.doctor_id
                    WHERE s.session_id = {tbl}.session_id
                      AND dp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                      AND g.revoked_at IS NULL
                      AND (g.valid_until IS NULL OR g.valid_until > now())
                )
            )
            WITH CHECK (
                EXISTS (
                    SELECT 1 FROM intake_session s
                    JOIN patient_profile pp ON pp.patient_id = s.patient_id
                    WHERE s.session_id = {tbl}.session_id
                      AND pp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                )
            );
            """
        )

    op.execute(
        """
        CREATE POLICY pol_appointment_access ON appointment
        USING (
            EXISTS (
                SELECT 1 FROM patient_profile pp
                WHERE pp.patient_id = appointment.patient_id
                  AND pp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
            OR EXISTS (
                SELECT 1 FROM availability_slot sl
                JOIN doctor_profile dp ON dp.doctor_id = sl.doctor_id
                WHERE sl.slot_id = appointment.slot_id
                  AND dp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
        )
        WITH CHECK (
            EXISTS (
                SELECT 1 FROM patient_profile pp
                WHERE pp.patient_id = appointment.patient_id
                  AND pp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
            OR EXISTS (
                SELECT 1 FROM availability_slot sl
                JOIN doctor_profile dp ON dp.doctor_id = sl.doctor_id
                WHERE sl.slot_id = appointment.slot_id
                  AND dp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
        );
        """
    )

    op.execute(
        """
        CREATE POLICY pol_consultation_access ON consultation
        USING (
            EXISTS (
                SELECT 1 FROM patient_profile pp
                WHERE pp.patient_id = consultation.patient_id
                  AND pp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
            OR EXISTS (
                SELECT 1 FROM doctor_profile dp
                WHERE dp.doctor_id = consultation.doctor_id
                  AND dp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
            OR EXISTS (
                SELECT 1 FROM record_access_grant g
                JOIN doctor_profile dp ON dp.doctor_id = g.doctor_id
                WHERE g.patient_id = consultation.patient_id
                  AND dp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                  AND g.revoked_at IS NULL
                  AND (g.valid_until IS NULL OR g.valid_until > now())
            )
        )
        WITH CHECK (
            EXISTS (
                SELECT 1 FROM doctor_profile dp
                WHERE dp.doctor_id = consultation.doctor_id
                  AND dp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
        );
        """
    )

    op.execute(
        """
        CREATE POLICY pol_prescription_access ON prescription
        USING (
            EXISTS (
                SELECT 1 FROM patient_profile pp
                WHERE pp.patient_id = prescription.patient_id
                  AND pp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
            OR EXISTS (
                SELECT 1 FROM doctor_profile dp
                WHERE dp.doctor_id = prescription.prescribed_by
                  AND dp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
            OR EXISTS (
                SELECT 1 FROM record_access_grant g
                JOIN doctor_profile dp ON dp.doctor_id = g.doctor_id
                WHERE g.patient_id = prescription.patient_id
                  AND dp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                  AND g.revoked_at IS NULL
                  AND (g.valid_until IS NULL OR g.valid_until > now())
            )
        )
        WITH CHECK (
            EXISTS (
                SELECT 1 FROM doctor_profile dp
                WHERE dp.doctor_id = prescription.prescribed_by
                  AND dp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
        );
        """
    )

    op.execute(
        """
        CREATE POLICY pol_prescription_item_access ON prescription_item
        USING (
            EXISTS (
                SELECT 1 FROM prescription p
                WHERE p.prescription_id = prescription_item.prescription_id
            )
        )
        WITH CHECK (
            EXISTS (
                SELECT 1 FROM prescription p
                JOIN doctor_profile dp ON dp.doctor_id = p.prescribed_by
                WHERE p.prescription_id = prescription_item.prescription_id
                  AND dp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
        );
        """
    )

    op.execute(
        """
        CREATE POLICY pol_medication_schedule_access ON medication_schedule
        USING (
            EXISTS (
                SELECT 1 FROM patient_profile pp
                WHERE pp.patient_id = medication_schedule.patient_id
                  AND pp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
            OR EXISTS (
                SELECT 1 FROM record_access_grant g
                JOIN doctor_profile dp ON dp.doctor_id = g.doctor_id
                WHERE g.patient_id = medication_schedule.patient_id
                  AND dp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                  AND g.revoked_at IS NULL
                  AND (g.valid_until IS NULL OR g.valid_until > now())
            )
        )
        WITH CHECK (
            EXISTS (
                SELECT 1 FROM prescription_item pi
                JOIN prescription p ON p.prescription_id = pi.prescription_id
                JOIN doctor_profile dp ON dp.doctor_id = p.prescribed_by
                WHERE pi.item_id = medication_schedule.item_id
                  AND dp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
        );
        """
    )

    op.execute(
        """
        CREATE POLICY pol_dose_event_access ON dose_event
        USING (
            EXISTS (
                SELECT 1 FROM medication_schedule ms
                WHERE ms.schedule_id = dose_event.schedule_id
            )
        )
        WITH CHECK (
            EXISTS (
                SELECT 1 FROM medication_schedule ms
                JOIN patient_profile pp ON pp.patient_id = ms.patient_id
                WHERE ms.schedule_id = dose_event.schedule_id
                  AND pp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
            OR EXISTS (
                SELECT 1 FROM medication_schedule ms
                JOIN prescription_item pi ON pi.item_id = ms.item_id
                JOIN prescription p ON p.prescription_id = pi.prescription_id
                JOIN doctor_profile dp ON dp.doctor_id = p.prescribed_by
                WHERE ms.schedule_id = dose_event.schedule_id
                  AND dp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
        );
        """
    )

    op.execute(
        """
        CREATE POLICY pol_follow_up_access ON follow_up
        USING (
            EXISTS (
                SELECT 1 FROM patient_profile pp
                WHERE pp.patient_id = follow_up.patient_id
                  AND pp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
            OR EXISTS (
                SELECT 1 FROM consultation c
                JOIN doctor_profile dp ON dp.doctor_id = c.doctor_id
                WHERE c.consultation_id = follow_up.consultation_id
                  AND dp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
        )
        WITH CHECK (
            EXISTS (
                SELECT 1 FROM consultation c
                JOIN doctor_profile dp ON dp.doctor_id = c.doctor_id
                WHERE c.consultation_id = follow_up.consultation_id
                  AND dp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
        );
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION trg_fn_record_access_grant_owner()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF NEW.patient_user_id IS NULL THEN
                SELECT user_id INTO NEW.patient_user_id
                FROM patient_profile
                WHERE patient_id = NEW.patient_id;
            END IF;
            RETURN NEW;
        END;
        $$;

        CREATE TRIGGER tr_record_access_grant_owner
        BEFORE INSERT ON record_access_grant
        FOR EACH ROW
        EXECUTE FUNCTION trg_fn_record_access_grant_owner();

        CREATE POLICY pol_record_access_grant_access ON record_access_grant
        USING (
            patient_user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            OR EXISTS (
                SELECT 1 FROM doctor_profile dp
                WHERE dp.doctor_id = record_access_grant.doctor_id
                  AND dp.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
        )
        WITH CHECK (
            patient_user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        );
        """
    )


def downgrade():
    op.execute("DROP TRIGGER IF EXISTS tr_record_access_grant_owner ON record_access_grant")
    op.execute("DROP FUNCTION IF EXISTS trg_fn_record_access_grant_owner()")
    rls_tables = (
        ("record_access_grant", "pol_record_access_grant_access"),
        ("follow_up", "pol_follow_up_access"),
        ("dose_event", "pol_dose_event_access"),
        ("medication_schedule", "pol_medication_schedule_access"),
        ("prescription_item", "pol_prescription_item_access"),
        ("prescription", "pol_prescription_access"),
        ("consultation", "pol_consultation_access"),
        ("appointment", "pol_appointment_access"),
        ("referral_result", "pol_referral_result_access"),
        ("session_answer", "pol_session_answer_access"),
        ("observation_daily_summary", "pol_observation_daily_summary_access"),
        ("health_observation", "pol_health_observation_access"),
        ("medical_document", "pol_medical_document_access"),
        ("intake_session", "pol_intake_session_access"),
        ("patient_profile", "pol_patient_profile_self"),
    )
    for tbl, pol in rls_tables:
        op.execute(f"DROP POLICY IF EXISTS {pol} ON {tbl}")
        op.execute(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY")

    for view_name in (
        "v_adherence_by_schedule",
        "v_followup_overview",
        "v_monthly_consultation_counts",
        "v_available_doctor_slots",
        "v_due_medications",
        "v_authorized_patient_timeline",
    ):
        op.execute(f"DROP VIEW IF EXISTS {view_name}")

    op.execute("DROP PROCEDURE IF EXISTS pr_finalize_consultation(UUID, UUID)")
    op.execute("DROP PROCEDURE IF EXISTS pr_confirm_prescription(UUID, UUID)")
    op.execute("DROP PROCEDURE IF EXISTS pr_reserve_appointment(UUID, UUID, UUID)")

    op.execute("DROP TRIGGER IF EXISTS tr_session_answer_validate ON session_answer")
    op.execute("DROP FUNCTION IF EXISTS trg_fn_session_answer_validate()")
    op.execute("DROP TRIGGER IF EXISTS tr_appointment_audit ON appointment")
    op.execute("DROP FUNCTION IF EXISTS trg_fn_appointment_audit()")
    op.execute("DROP TRIGGER IF EXISTS tr_health_observation_daily_summary ON health_observation")
    op.execute("DROP FUNCTION IF EXISTS trg_fn_health_observation_daily_summary()")
    op.execute("DROP TRIGGER IF EXISTS tr_prescription_item_audit ON prescription_item")
    op.execute("DROP FUNCTION IF EXISTS trg_fn_prescription_item_audit()")
    op.execute("DROP TRIGGER IF EXISTS tr_medication_schedule_validate ON medication_schedule")
    op.execute("DROP FUNCTION IF EXISTS trg_fn_medication_schedule_validate()")

    op.execute("DROP FUNCTION IF EXISTS fn_doctor_match_score(UUID, SMALLINT, TEXT, TIMESTAMPTZ)")
    op.execute("DROP FUNCTION IF EXISTS fn_recorded_adherence(UUID, TIMESTAMPTZ, TIMESTAMPTZ)")
    op.execute("DROP FUNCTION IF EXISTS fn_next_due_at(UUID, TIMESTAMPTZ)")
