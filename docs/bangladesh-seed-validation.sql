\set ON_ERROR_STOP on
\pset pager off
BEGIN READ ONLY;

SELECT version_num AS alembic_revision FROM public.alembic_version;

-- Default fixture: 8 divisions, 64 districts, 300 staffed localities and 320 facilities.
SELECT count(DISTINCT division) AS divisions, count(DISTINCT district) AS districts,
       count(DISTINCT (division, district, area_name)) AS facility_localities,
       count(*) AS listed_facilities
FROM aurore.facility_directory
WHERE name LIKE '[Aurore Synthetic] %' AND is_demo;

SELECT
    (SELECT count(*) FROM public.patient_profile WHERE full_name LIKE '[Aurore Synthetic] %') AS core_patients,
    (SELECT count(*) FROM public.doctor_profile WHERE registration_no LIKE 'AURORE-SYNTH-BD-%') AS core_doctors,
    (SELECT count(*) FROM public.doctors WHERE name LIKE '[Aurore Synthetic] %') AS demo_doctors,
    (SELECT count(*) FROM public.user_account
       WHERE email LIKE '%@bangladesh.aurore.invalid' AND status = 'active') AS login_accounts,
    (SELECT count(*) FROM public.consultation c JOIN public.doctor_profile d USING (doctor_id)
       WHERE c.status = 'finalized' AND d.registration_no LIKE 'AURORE-SYNTH-BD-%') AS finalized_visits;

-- After the first default apply, expect 6,000 future slots per surface and
-- 1,600 doctors per surface with a slot in the next three days.
WITH discoverable AS (
    SELECT 'demo' AS surface, d.id AS doctor, s.id AS slot, s.starts_at
    FROM public.doctors d JOIN public.available_slots s ON s.doctor_id = d.id
    WHERE d.name LIKE '[Aurore Synthetic] %' AND s.status = 'available' AND s.starts_at > now()
      AND NOT EXISTS (SELECT 1 FROM public.appointments a WHERE a.slot_id = s.id AND a.status = 'confirmed')
    UNION ALL
    SELECT 'core', d.doctor_id::text, v.slot_id::text, v.starts_at
    FROM public.doctor_profile d JOIN public.v_available_doctor_slots v USING (doctor_id)
    WHERE d.registration_no LIKE 'AURORE-SYNTH-BD-%'
)
SELECT surface, count(DISTINCT slot) AS future_slots,
       count(DISTINCT doctor) FILTER (WHERE starts_at <= now() + interval '3 days') AS doctors_with_near_term_slots
FROM discoverable GROUP BY surface ORDER BY surface;

-- The following checks should return zero rows.
WITH windows AS (
    SELECT d.id AS doctor_id, s.id AS slot_id, s.starts_at, s.starts_at + interval '30 minutes' AS ends_at
    FROM public.doctors d JOIN public.available_slots s ON s.doctor_id = d.id
    WHERE d.name LIKE '[Aurore Synthetic] %'
    UNION ALL
    SELECT d.doctor_id::text, s.slot_id::text, s.starts_at, s.ends_at
    FROM public.doctor_profile d JOIN public.availability_slot s USING (doctor_id)
    WHERE d.registration_no LIKE 'AURORE-SYNTH-BD-%'
), ordered AS (
    SELECT *, lead(starts_at) OVER (PARTITION BY doctor_id ORDER BY starts_at, slot_id) AS next_start
    FROM windows
)
SELECT doctor_id, slot_id, starts_at, ends_at, next_start
FROM ordered WHERE ends_at <= starts_at OR ends_at > next_start;

SELECT f.id AS mismatched_facility
FROM public.facilities f
LEFT JOIN public.facility c ON c.facility_id::text = f.id
LEFT JOIN aurore.facility_directory p ON p.facility_id = c.facility_id
WHERE f.name LIKE '[Aurore Synthetic] %'
  AND (c.name IS DISTINCT FROM f.name OR p.name IS DISTINCT FROM f.name
       OR c.district IS DISTINCT FROM f.district OR p.district IS DISTINCT FROM f.district
       OR p.is_demo IS DISTINCT FROM true OR p.phone IS NOT NULL OR p.email IS NOT NULL OR p.website IS NOT NULL);

SELECT d.id AS mismatched_doctor
FROM public.doctors d
LEFT JOIN public.doctor_profile p ON p.doctor_id::text = d.id
LEFT JOIN public.doctor_specialties ds ON ds.doctor_id = d.id AND ds.role = 'primary'
LEFT JOIN public.specialties sp ON sp.id = ds.specialty_id
LEFT JOIN public.doctor_specialty cs ON cs.doctor_id = p.doctor_id AND cs.role = 'primary'
LEFT JOIN public.specialty cp ON cp.specialty_id = cs.specialty_id
WHERE d.name LIKE '[Aurore Synthetic] %'
  AND (p.full_name IS DISTINCT FROM d.name OR cp.name IS NULL OR cp.name IS DISTINCT FROM sp.name
       OR EXISTS (SELECT 1 FROM public.availability_slot s WHERE s.doctor_id = p.doctor_id
                    AND s.facility_id::text <> d.facility_id));

SELECT f.district AS district_missing_specialty, count(DISTINCT ds.specialty_id) AS specialties
FROM public.facilities f
LEFT JOIN public.doctors d ON d.facility_id = f.id
LEFT JOIN public.doctor_specialties ds ON ds.doctor_id = d.id AND ds.role = 'primary'
WHERE f.name LIKE '[Aurore Synthetic] %'
GROUP BY f.district HAVING count(DISTINCT ds.specialty_id) <> 3;

COMMIT;
