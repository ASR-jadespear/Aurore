/* =====================================================================
   AURORE - database schema (PostgreSQL 15 or newer)

   Install through Alembic revision 0002. For standalone inspection use
   psql -X -1 -v ON_ERROR_STOP=1 -d <scratch-db> -f aurore_schema.sql.

   How the application must connect
   --------------------------------
   * The web server logs in with a login role that is a member of
     aurore_app. After authenticating a user it must run, inside EVERY
     transaction:
         SELECT set_config('aurore.user_id', '<user uuid>', true);
     The database then enforces who may see and change what.
   * Login and recovery use the separate aurore_auth service role.
   * Trusted jobs use aurore_worker with explicit table policies.
   * The v0.1 synthetic API does not impersonate registered users.

   Sections
     1 Setup            7 Consultations and sharing
     2 Identity         8 Records and reminders
     3 Reference data   9 Library, alerts, audit
     4 Patients        10 Functions and procedures
     5 Care providers  11 Triggers
     6 Intake and AI   12 Views, row-level security, grants, seed data
   ===================================================================== */

/* ============================ 1. SETUP ============================ */
CREATE EXTENSION IF NOT EXISTS citext WITH SCHEMA public;
CREATE EXTENSION IF NOT EXISTS btree_gist WITH SCHEMA public;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aurore_app') THEN
    CREATE ROLE aurore_app NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aurore_worker') THEN
    CREATE ROLE aurore_worker NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aurore_analytics') THEN
    CREATE ROLE aurore_analytics NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aurore_auth') THEN
    CREATE ROLE aurore_auth NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aurore_directory') THEN
    CREATE ROLE aurore_directory NOLOGIN;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles
             WHERE rolname IN ('aurore_app','aurore_worker','aurore_analytics','aurore_auth','aurore_directory')
               AND (rolsuper OR rolbypassrls OR rolcanlogin OR rolcreaterole OR rolcreatedb OR rolreplication)) THEN
    RAISE EXCEPTION 'Aurore group roles must be non-login roles without elevated privileges';
  END IF;
END $$;

CREATE SCHEMA aurore;
SELECT set_config('aurore.install_search_path', current_setting('search_path'), true);
SET LOCAL search_path = aurore, public;

/* ---------- Fixed value lists ---------- */
CREATE TYPE language_code       AS ENUM ('en','bn');
CREATE TYPE account_status      AS ENUM ('active','suspended','closed');
CREATE TYPE token_purpose       AS ENUM ('verify_email','verify_phone','reset_password');
CREATE TYPE sex_type            AS ENUM ('female','male','intersex','undisclosed');
CREATE TYPE history_type        AS ENUM ('condition','surgery','family_history','lifestyle','vaccination','other');
CREATE TYPE consent_type        AS ENUM ('care_features','anonymous_analytics');
CREATE TYPE facility_type       AS ENUM ('hospital','clinic','diagnostic_center','pharmacy','ambulance','other');
CREATE TYPE operational_status  AS ENUM ('open','limited','closed','unknown');
CREATE TYPE verification_status AS ENUM ('pending','verified','rejected','suspended');
CREATE TYPE consultation_mode   AS ENUM ('in_person','video','phone');
CREATE TYPE appointment_status  AS ENUM ('requested','confirmed','completed','cancelled','rejected','no_show');
CREATE TYPE ai_purpose          AS ENUM ('questioning','document_extraction','summarisation','library_assistant');
CREATE TYPE protocol_status     AS ENUM ('draft','active','retired');
CREATE TYPE answer_type         AS ENUM ('text','yes_no','number','single_choice','multi_choice','date');
CREATE TYPE answer_clarity      AS ENUM ('clear','incomplete','unclear');
CREATE TYPE urgency_level       AS ENUM ('routine','soon','urgent','emergency');  -- order matters
CREATE TYPE intake_status       AS ENUM ('in_progress','awaiting_confirmation','completed','abandoned','escalated_emergency');
CREATE TYPE message_sender      AS ENUM ('patient','assistant','system');
CREATE TYPE file_kind           AS ENUM ('prescription','lab_report','symptom_image','discharge_summary','other');
CREATE TYPE extraction_status   AS ENUM ('pending','processing','needs_review','confirmed','rejected','failed');
CREATE TYPE consultation_status AS ENUM ('draft','final');
CREATE TYPE task_status         AS ENUM ('open','done','cancelled');
CREATE TYPE share_scope         AS ENUM ('full_record','selected_items');
CREATE TYPE reminder_type       AS ENUM ('medicine','appointment','follow_up','custom');
CREATE TYPE delivery_status     AS ENUM ('pending','sent','failed','acknowledged','skipped');
CREATE TYPE article_status      AS ENUM ('draft','in_review','published','retired');
CREATE TYPE assistant_mode      AS ENUM ('library_retrieval','own_words_summary');
CREATE TYPE alert_status        AS ENUM ('open','acknowledged','dismissed','escalated');


/* =========================== 2. IDENTITY ========================== */
CREATE TABLE users (
  user_id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email              citext UNIQUE,
  phone              text   UNIQUE CHECK (phone ~ '^\+?[0-9]{8,15}$'),
  password_hash      text   NOT NULL,          -- argon2id/bcrypt, hashed by the server
  full_name          text   NOT NULL CHECK (length(btrim(full_name)) > 0),
  preferred_language language_code  NOT NULL DEFAULT 'en',
  time_zone          text           NOT NULL DEFAULT 'Asia/Dhaka',
  status             account_status NOT NULL DEFAULT 'active',
  email_verified_at  timestamptz,
  phone_verified_at  timestamptz,
  failed_login_count int NOT NULL DEFAULT 0 CHECK (failed_login_count >= 0),
  locked_until       timestamptz,
  last_login_at      timestamptz,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  CHECK (email IS NOT NULL OR phone IS NOT NULL),
  CHECK (email IS NULL OR btrim(email::text) <> ''),
  CHECK (email_verified_at IS NULL OR email IS NOT NULL),
  CHECK (phone_verified_at IS NULL OR phone IS NOT NULL)
);

CREATE TABLE roles (
  role_id     smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  role_code   text NOT NULL UNIQUE,            -- patient, doctor, facility_staff, admin, content_reviewer
  description text NOT NULL
);

CREATE TABLE permissions (
  permission_id   smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  permission_code text NOT NULL UNIQUE,        -- e.g. doctors.verify
  description     text NOT NULL
);

CREATE TABLE role_permissions (
  role_id       smallint NOT NULL REFERENCES roles,
  permission_id smallint NOT NULL REFERENCES permissions,
  PRIMARY KEY (role_id, permission_id)
);

CREATE TABLE user_roles (
  user_id    uuid     NOT NULL REFERENCES users,
  role_id    smallint NOT NULL REFERENCES roles,
  granted_by uuid     REFERENCES users,
  granted_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, role_id)
);

CREATE TABLE user_sessions (
  session_id  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id     uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  token_hash  text NOT NULL UNIQUE,
  user_agent  text,
  ip_address  inet,
  created_at  timestamptz NOT NULL DEFAULT now(),
  expires_at  timestamptz NOT NULL,
  revoked_at  timestamptz,
  CHECK (expires_at > created_at),
  CHECK (revoked_at >= created_at)
);

CREATE TABLE account_tokens (               -- verification and account recovery
  token_id   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id    uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  purpose    token_purpose NOT NULL,
  token_hash text NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL,
  used_at    timestamptz,
  CHECK (expires_at > created_at),
  CHECK (used_at >= created_at AND used_at <= expires_at)
);


/* ======================== 3. REFERENCE DATA ======================= */
CREATE TABLE localities (
  locality_id int GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  division    text NOT NULL,
  district    text NOT NULL,
  area_name   text NOT NULL,                 -- upazila / thana / neighbourhood
  latitude    numeric(9,6) CHECK (latitude  BETWEEN -90  AND 90),
  longitude   numeric(9,6) CHECK (longitude BETWEEN -180 AND 180),
  UNIQUE (division, district, area_name)
);

CREATE TABLE specialties (
  specialty_id   smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  specialty_code text NOT NULL UNIQUE,
  name_en        text NOT NULL,
  name_bn        text NOT NULL
);

CREATE TABLE symptom_categories (            -- "illness sectors"
  category_id   smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  category_code text NOT NULL UNIQUE,
  name_en       text NOT NULL,
  name_bn       text NOT NULL,
  is_active     boolean NOT NULL DEFAULT true
);

CREATE TABLE category_specialties (          -- which doctor type handles which sector
  category_id  smallint NOT NULL REFERENCES symptom_categories,
  specialty_id smallint NOT NULL REFERENCES specialties,
  priority     smallint NOT NULL DEFAULT 1 CHECK (priority > 0),
  PRIMARY KEY (category_id, specialty_id)
);

CREATE TABLE ai_models (
  model_id   smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  model_name text NOT NULL,                  -- MedGemma, Qwen ...
  version    text NOT NULL,
  purpose    ai_purpose NOT NULL,
  is_active  boolean NOT NULL DEFAULT true,
  UNIQUE (model_name, version, purpose)
);

CREATE TABLE protocols (
  protocol_id smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  category_id smallint NOT NULL REFERENCES symptom_categories,
  name        text NOT NULL UNIQUE,
  UNIQUE (protocol_id, category_id)
);

CREATE TABLE protocol_versions (
  protocol_version_id int GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  protocol_id  smallint NOT NULL,
  category_id  smallint NOT NULL,
  version_no   int NOT NULL CHECK (version_no > 0),
  status       protocol_status NOT NULL DEFAULT 'draft',
  created_by   uuid REFERENCES users,
  published_by uuid REFERENCES users,
  published_at timestamptz,
  created_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (protocol_id, version_no),
  UNIQUE (protocol_version_id, category_id),
  FOREIGN KEY (protocol_id, category_id) REFERENCES protocols (protocol_id, category_id),
  CHECK (status = 'draft' OR (published_by IS NOT NULL AND published_at IS NOT NULL))
);
CREATE UNIQUE INDEX one_active_version_per_protocol
  ON protocol_versions (protocol_id) WHERE status = 'active';

CREATE TABLE protocol_questions (
  question_id         int GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  protocol_version_id int  NOT NULL REFERENCES protocol_versions,
  question_key        text NOT NULL,          -- e.g. fever_days
  text_en             text NOT NULL,
  text_bn             text NOT NULL,
  answer_type         answer_type NOT NULL,
  choices             jsonb,
  is_required         boolean NOT NULL DEFAULT true,
  display_order       int NOT NULL CHECK (display_order >= 0),
  UNIQUE (protocol_version_id, question_key),
  UNIQUE (protocol_version_id, display_order),
  UNIQUE (question_id, protocol_version_id),
  CHECK (CASE WHEN answer_type IN ('single_choice','multi_choice')
    THEN choices IS NOT NULL AND jsonb_typeof(choices) = 'array' AND jsonb_array_length(choices) > 0
    ELSE choices IS NULL END)
);

CREATE TABLE protocol_red_flags (            -- fixed safety rules, independent of the AI
  red_flag_id         int GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  question_id         int NOT NULL REFERENCES protocol_questions,
  operator            text NOT NULL CHECK (operator IN ('equals','contains','at_least','at_most')),
  match_value         text NOT NULL,
  description         text NOT NULL,
  advice_en           text NOT NULL,
  advice_bn           text NOT NULL,
  CHECK (operator NOT IN ('at_least','at_most') OR match_value ~ '^-?[0-9]+(\.[0-9]+)?$')
);


/* =========================== 4. PATIENTS ========================== */
CREATE TABLE patients (
  patient_id              uuid PRIMARY KEY REFERENCES users,
  date_of_birth           date,
  sex                     sex_type NOT NULL DEFAULT 'undisclosed',
  blood_group             text CHECK (blood_group IN ('A+','A-','B+','B-','AB+','AB-','O+','O-')),
  height_cm               numeric(5,1) CHECK (height_cm BETWEEN 20 AND 260),
  locality_id             int REFERENCES localities,
  emergency_contact_name  text,
  emergency_contact_phone text,
  updated_at              timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE patient_history (
  history_id  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  patient_id  uuid NOT NULL REFERENCES patients,
  entry_type  history_type NOT NULL,
  title       text NOT NULL,
  details     text,
  onset_date  date,
  end_date    date,
  created_at  timestamptz NOT NULL DEFAULT now(),
  CHECK (end_date IS NULL OR onset_date IS NULL OR end_date >= onset_date)
);

CREATE TABLE patient_allergies (
  allergy_id  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  patient_id  uuid NOT NULL REFERENCES patients,
  allergen    text NOT NULL,
  reaction    text,
  severity    text CHECK (severity IN ('mild','moderate','severe')),
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX one_row_per_allergen ON patient_allergies (patient_id, lower(allergen));

CREATE TABLE patient_consents (              -- append only; newest row wins
  consent_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  patient_id     uuid NOT NULL REFERENCES patients,
  consent_type   consent_type NOT NULL,
  is_granted     boolean NOT NULL,
  policy_version text NOT NULL CHECK (btrim(policy_version) <> ''),
  recorded_at    timestamptz NOT NULL DEFAULT clock_timestamp()
);


/* ======================== 5. CARE PROVIDERS ======================= */
CREATE TABLE facilities (
  facility_id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name               text NOT NULL,
  facility_type      facility_type NOT NULL,
  locality_id        int  NOT NULL REFERENCES localities,
  address            text NOT NULL,
  phone              text,
  email              citext,
  website            text,
  operational_status operational_status NOT NULL DEFAULT 'unknown',
  status_note        text,
  status_updated_at  timestamptz NOT NULL DEFAULT now(),
  status_updated_by  uuid REFERENCES users,
  is_listed          boolean NOT NULL DEFAULT true,
  is_demo            boolean NOT NULL DEFAULT false
);

CREATE TABLE services (
  service_id smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  name_en    text NOT NULL UNIQUE,
  name_bn    text NOT NULL
);

CREATE TABLE facility_services (
  facility_id uuid     NOT NULL REFERENCES facilities ON DELETE CASCADE,
  service_id  smallint NOT NULL REFERENCES services,
  notes       text,
  PRIMARY KEY (facility_id, service_id)
);

CREATE TABLE facility_staff (
  facility_id uuid NOT NULL REFERENCES facilities,
  user_id     uuid NOT NULL REFERENCES users,
  job_title   text NOT NULL,
  is_active   boolean NOT NULL DEFAULT true,
  PRIMARY KEY (facility_id, user_id)
);

CREATE TABLE doctors (
  doctor_id           uuid PRIMARY KEY REFERENCES users,
  license_number      text NOT NULL UNIQUE,   -- e.g. BMDC registration number
  qualifications      text NOT NULL,
  biography           text,
  practising_since    date,
  verification_status verification_status NOT NULL DEFAULT 'pending',
  accepting_patients  boolean NOT NULL DEFAULT true
);

CREATE TABLE doctor_specialties (
  doctor_id    uuid     NOT NULL REFERENCES doctors,
  specialty_id smallint NOT NULL REFERENCES specialties,
  is_primary   boolean  NOT NULL DEFAULT false,
  PRIMARY KEY (doctor_id, specialty_id)
);
CREATE UNIQUE INDEX one_primary_specialty ON doctor_specialties (doctor_id) WHERE is_primary;

CREATE TABLE doctor_verifications (          -- decision history
  verification_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  doctor_id       uuid NOT NULL REFERENCES doctors,
  decision        verification_status NOT NULL,
  decided_by      uuid NOT NULL REFERENCES users,
  note            text,
  decided_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE practice_locations (            -- where and how a doctor can be reached
  practice_location_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  doctor_id        uuid NOT NULL REFERENCES doctors,
  facility_id      uuid REFERENCES facilities,
  locality_id      int  NOT NULL REFERENCES localities,
  chamber_address  text NOT NULL,
  contact_phone    text NOT NULL,
  contact_email    citext,
  consultation_fee numeric(10,2) CHECK (consultation_fee >= 0),
  auto_confirm     boolean NOT NULL DEFAULT true,
  is_active        boolean NOT NULL DEFAULT true,
  UNIQUE (practice_location_id, doctor_id)
);

CREATE TABLE appointment_slots (
  slot_id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  doctor_id            uuid NOT NULL,
  practice_location_id uuid NOT NULL,
  starts_at            timestamptz NOT NULL,
  ends_at              timestamptz NOT NULL,
  mode                 consultation_mode NOT NULL DEFAULT 'in_person',
  is_open              boolean NOT NULL DEFAULT true,
  FOREIGN KEY (practice_location_id, doctor_id)
    REFERENCES practice_locations (practice_location_id, doctor_id),
  CHECK (ends_at > starts_at),
  CONSTRAINT doctor_slots_do_not_overlap
    EXCLUDE USING gist (doctor_id WITH =, tstzrange(starts_at, ends_at) WITH &&) WHERE (is_open)
);


/* ======================== 6. INTAKE AND AI ======================== */
CREATE TABLE symptom_intakes (
  intake_id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  patient_id          uuid NOT NULL REFERENCES patients,
  category_id         smallint NOT NULL REFERENCES symptom_categories,
  protocol_version_id int  NOT NULL,
  model_id            smallint REFERENCES ai_models,
  language            language_code NOT NULL,
  chief_complaint     text NOT NULL CHECK (btrim(chief_complaint) <> ''),
  status              intake_status NOT NULL DEFAULT 'in_progress',
  urgency             urgency_level NOT NULL DEFAULT 'routine',
  started_at          timestamptz NOT NULL DEFAULT now(),
  completed_at        timestamptz,
  UNIQUE (intake_id, patient_id),
  UNIQUE (intake_id, protocol_version_id),
  FOREIGN KEY (protocol_version_id, category_id) REFERENCES protocol_versions (protocol_version_id, category_id),
  CHECK (completed_at >= started_at),
  CHECK ((status IN ('completed','abandoned') AND completed_at IS NOT NULL)
      OR (status IN ('in_progress','awaiting_confirmation') AND completed_at IS NULL)
      OR status = 'escalated_emergency')
);

CREATE TABLE intake_messages (
  message_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  intake_id  uuid NOT NULL REFERENCES symptom_intakes ON DELETE CASCADE,
  sender     message_sender NOT NULL,
  content    text NOT NULL CHECK (btrim(content) <> ''),
  sent_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (message_id, intake_id)
);

CREATE TABLE intake_answers (
  intake_id           uuid NOT NULL,
  question_id         int  NOT NULL,
  protocol_version_id int  NOT NULL,
  answer_text         text NOT NULL,          -- normalised: yes/no, a number, a choice...
  clarity             answer_clarity NOT NULL,
  clarification_count int NOT NULL DEFAULT 0 CHECK (clarification_count >= 0),
  source_message_id   bigint,
  answered_at         timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (intake_id, question_id),
  FOREIGN KEY (intake_id, protocol_version_id) REFERENCES symptom_intakes (intake_id, protocol_version_id) ON DELETE CASCADE,
  FOREIGN KEY (question_id, protocol_version_id) REFERENCES protocol_questions (question_id, protocol_version_id),
  FOREIGN KEY (source_message_id, intake_id) REFERENCES intake_messages (message_id, intake_id)
);

CREATE TABLE intake_red_flag_hits (
  intake_id   uuid NOT NULL REFERENCES symptom_intakes ON DELETE CASCADE,
  red_flag_id int  NOT NULL REFERENCES protocol_red_flags,
  detected_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (intake_id, red_flag_id)
);

CREATE TABLE intake_summaries (              -- the structured result
  intake_id            uuid PRIMARY KEY REFERENCES symptom_intakes ON DELETE CASCADE,
  summary_text         text  NOT NULL,
  structured_data      jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(structured_data) = 'object'),
  model_id             smallint REFERENCES ai_models,
  created_at           timestamptz NOT NULL DEFAULT now(),
  patient_confirmed_at timestamptz CHECK (patient_confirmed_at >= created_at)
);

CREATE TABLE intake_specialty_recommendations (
  intake_id    uuid     NOT NULL REFERENCES symptom_intakes ON DELETE CASCADE,
  specialty_id smallint NOT NULL REFERENCES specialties,
  rank         smallint NOT NULL CHECK (rank > 0),
  reason       text,
  PRIMARY KEY (intake_id, specialty_id),
  UNIQUE (intake_id, rank)
);


/* ================= 7. FILES, APPOINTMENTS, CONSULTS =============== */
CREATE TABLE medical_files (
  file_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  patient_id    uuid NOT NULL REFERENCES patients,
  uploaded_by   uuid NOT NULL REFERENCES users,
  file_kind     file_kind NOT NULL,
  storage_key   text NOT NULL UNIQUE,        -- file sits in encrypted object storage
  original_name text NOT NULL,
  mime_type     text NOT NULL CHECK (mime_type IN ('image/jpeg','image/png','image/webp','application/pdf')),
  size_bytes    bigint NOT NULL CHECK (size_bytes > 0 AND size_bytes <= 20971520),
  sha256        text NOT NULL CHECK (sha256 ~ '^[a-f0-9]{64}$'),
  document_date date,
  uploaded_at   timestamptz NOT NULL DEFAULT now(),
  deleted_at    timestamptz,
  UNIQUE (file_id, patient_id)
);

CREATE TABLE intake_files (
  intake_id  uuid NOT NULL,
  file_id    uuid NOT NULL,
  patient_id uuid NOT NULL,
  PRIMARY KEY (intake_id, file_id),
  FOREIGN KEY (intake_id, patient_id) REFERENCES symptom_intakes (intake_id, patient_id) ON DELETE CASCADE,
  FOREIGN KEY (file_id, patient_id)   REFERENCES medical_files (file_id, patient_id)
);

CREATE TABLE document_extractions (          -- Qwen OCR output, reviewed before use
  extraction_id  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  file_id        uuid NOT NULL REFERENCES medical_files,
  model_id       smallint REFERENCES ai_models,
  status         extraction_status NOT NULL DEFAULT 'pending',
  raw_text       text,
  extracted_data jsonb CHECK (jsonb_typeof(extracted_data) = 'object'),
  reviewed_data  jsonb CHECK (jsonb_typeof(reviewed_data) = 'object'),
  error_message  text,
  reviewed_by    uuid REFERENCES users,
  reviewed_at    timestamptz,
  created_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (extraction_id, file_id),
  CHECK (reviewed_at >= created_at),
  CHECK ((status IN ('confirmed','rejected')) = (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)),
  CHECK (status <> 'confirmed' OR reviewed_data IS NOT NULL)
);
CREATE UNIQUE INDEX one_confirmed_extraction_per_file
  ON document_extractions (file_id) WHERE status = 'confirmed';

CREATE TABLE appointments (
  appointment_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  slot_id             uuid NOT NULL REFERENCES appointment_slots,
  patient_id          uuid NOT NULL REFERENCES patients,
  intake_id           uuid,
  status              appointment_status NOT NULL,
  reason              text,
  cancellation_reason text,
  booked_at           timestamptz NOT NULL DEFAULT now(),
  UNIQUE (appointment_id, patient_id),
  FOREIGN KEY (intake_id, patient_id) REFERENCES symptom_intakes (intake_id, patient_id)
);
/* THE double-booking guarantee: */
CREATE UNIQUE INDEX one_confirmed_booking_per_slot
  ON appointments (slot_id) WHERE status IN ('confirmed','completed','no_show');
CREATE UNIQUE INDEX one_live_booking_per_patient_slot
  ON appointments (slot_id, patient_id) WHERE status IN ('requested','confirmed');

CREATE TABLE appointment_status_history (
  history_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  appointment_id uuid NOT NULL REFERENCES appointments,
  old_status     appointment_status,
  new_status     appointment_status NOT NULL,
  changed_by     uuid REFERENCES users,
  changed_at     timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE consultations (
  consultation_id   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  patient_id        uuid NOT NULL REFERENCES patients,
  doctor_id         uuid NOT NULL REFERENCES doctors,
  appointment_id    uuid UNIQUE,
  notes             text,
  diagnosis         text,
  care_instructions text,
  status            consultation_status NOT NULL DEFAULT 'draft',
  consulted_at      timestamptz NOT NULL DEFAULT now(),
  finalized_at      timestamptz,
  UNIQUE (consultation_id, patient_id),
  CHECK ((status = 'final') = (finalized_at IS NOT NULL)),
  FOREIGN KEY (appointment_id, patient_id) REFERENCES appointments (appointment_id, patient_id)
);

CREATE TABLE consultation_amendments (       -- final notes are corrected by adding, not editing
  amendment_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  consultation_id uuid NOT NULL REFERENCES consultations,
  author_id       uuid NOT NULL REFERENCES doctors,
  amendment_text  text NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE follow_up_tasks (
  task_id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  consultation_id uuid NOT NULL,
  patient_id      uuid NOT NULL,
  description     text NOT NULL,
  due_date        date NOT NULL,
  status          task_status NOT NULL DEFAULT 'open',
  completed_at    timestamptz,
  UNIQUE (task_id, patient_id),
  CHECK ((status = 'done') = (completed_at IS NOT NULL)),
  FOREIGN KEY (consultation_id, patient_id) REFERENCES consultations (consultation_id, patient_id)
);

CREATE TABLE record_shares (                 -- patient lets one doctor see records
  share_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  patient_id     uuid NOT NULL REFERENCES patients,
  doctor_id      uuid NOT NULL REFERENCES doctors,
  scope          share_scope NOT NULL,
  appointment_id uuid,
  granted_at     timestamptz NOT NULL DEFAULT now(),
  expires_at     timestamptz NOT NULL,
  revoked_at     timestamptz,
  FOREIGN KEY (appointment_id, patient_id) REFERENCES appointments (appointment_id, patient_id),
  UNIQUE (share_id, patient_id),
  CHECK (expires_at > granted_at)
);

CREATE TABLE record_share_items (
  share_item_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  share_id      uuid NOT NULL,
  patient_id    uuid NOT NULL,
  file_id       uuid,
  intake_id     uuid,
  CHECK (num_nonnulls(file_id, intake_id) = 1),
  FOREIGN KEY (share_id, patient_id)  REFERENCES record_shares (share_id, patient_id) ON DELETE CASCADE,
  FOREIGN KEY (file_id, patient_id)   REFERENCES medical_files (file_id, patient_id),
  FOREIGN KEY (intake_id, patient_id) REFERENCES symptom_intakes (intake_id, patient_id),
  UNIQUE (share_id, file_id),
  UNIQUE (share_id, intake_id)
);


/* ===================== 8. RECORDS AND REMINDERS =================== */
CREATE TABLE medicines (
  medicine_id  int GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  generic_name text NOT NULL,
  brand_name   text NOT NULL DEFAULT '',
  dosage_form  text NOT NULL,
  strength     text NOT NULL,
  UNIQUE (generic_name, brand_name, dosage_form, strength)
);

CREATE TABLE prescriptions (
  prescription_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  patient_id      uuid NOT NULL REFERENCES patients,
  doctor_id       uuid REFERENCES doctors,     -- set when written inside Aurore
  prescriber_name text,                        -- for scanned outside prescriptions
  consultation_id uuid,
  file_id         uuid,
  extraction_id   uuid UNIQUE,
  issued_on       date NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (prescription_id, patient_id),
  FOREIGN KEY (consultation_id, patient_id) REFERENCES consultations (consultation_id, patient_id),
  FOREIGN KEY (file_id, patient_id)         REFERENCES medical_files (file_id, patient_id),
  FOREIGN KEY (extraction_id, file_id)      REFERENCES document_extractions (extraction_id, file_id),
  CHECK (extraction_id IS NULL OR file_id IS NOT NULL)
);

CREATE TABLE prescription_items (
  item_id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  prescription_id uuid NOT NULL REFERENCES prescriptions ON DELETE CASCADE,
  medicine_id     int REFERENCES medicines,
  medicine_name   text NOT NULL,               -- exactly as written
  dose_amount     numeric(8,2) CHECK (dose_amount > 0),
  dose_unit       text,
  frequency_text  text NOT NULL,               -- e.g. 1+0+1
  instructions    text,
  start_date      date,
  end_date        date,
  CHECK (end_date IS NULL OR start_date IS NULL OR end_date >= start_date)
);

CREATE TABLE lab_reports (
  report_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  patient_id    uuid NOT NULL REFERENCES patients,
  file_id       uuid,
  extraction_id uuid UNIQUE,
  title         text NOT NULL,
  lab_name      text,
  report_date   date NOT NULL,
  FOREIGN KEY (file_id, patient_id)    REFERENCES medical_files (file_id, patient_id),
  FOREIGN KEY (extraction_id, file_id) REFERENCES document_extractions (extraction_id, file_id),
  CHECK (extraction_id IS NULL OR file_id IS NOT NULL)
);

CREATE TABLE lab_results (
  result_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  report_id      uuid NOT NULL REFERENCES lab_reports ON DELETE CASCADE,
  test_name      text NOT NULL,
  value_numeric  numeric,
  value_text     text,
  unit           text,
  reference_low  numeric,
  reference_high numeric,
  flag           text GENERATED ALWAYS AS (
                   CASE WHEN value_numeric < reference_low  THEN 'low'
                        WHEN value_numeric > reference_high THEN 'high'
                        WHEN value_numeric IS NOT NULL AND num_nonnulls(reference_low, reference_high) > 0 THEN 'normal'
                   END) STORED,
  CHECK (num_nonnulls(value_numeric, value_text) >= 1),
  CHECK (reference_low <= reference_high)
);

CREATE TABLE vital_readings (                -- chart data
  reading_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  patient_id      uuid NOT NULL REFERENCES patients,
  vital_type      text NOT NULL CHECK (vital_type IN
                    ('blood_pressure','heart_rate','temperature_c','weight_kg','glucose_mmol_l','spo2_percent')),
  value_primary   numeric NOT NULL,
  value_secondary numeric,                   -- diastolic pressure
  measured_at     timestamptz NOT NULL,
  CHECK ((vital_type = 'blood_pressure') = (value_secondary IS NOT NULL))
);

CREATE TABLE record_summaries (              -- AI-drafted overview of the record
  summary_id   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  patient_id   uuid NOT NULL REFERENCES patients,
  summary_text text NOT NULL,
  model_id     smallint REFERENCES ai_models,
  created_at   timestamptz NOT NULL DEFAULT now(),
  confirmed_at timestamptz
);

CREATE TABLE reminders (
  reminder_id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  patient_id           uuid NOT NULL REFERENCES patients,
  reminder_type        reminder_type NOT NULL,
  title                text NOT NULL,
  prescription_item_id uuid REFERENCES prescription_items ON DELETE CASCADE,
  appointment_id       uuid,
  task_id              uuid,
  remind_at            timestamptz,            -- one-off
  daily_time           time,                   -- repeating
  start_date           date,
  end_date             date,
  is_active            boolean NOT NULL DEFAULT true,
  FOREIGN KEY (appointment_id, patient_id) REFERENCES appointments (appointment_id, patient_id),
  FOREIGN KEY (task_id, patient_id)        REFERENCES follow_up_tasks (task_id, patient_id),
  CHECK ((remind_at IS NULL) <> (daily_time IS NULL)),
  CHECK (daily_time IS NOT NULL OR (start_date IS NULL AND end_date IS NULL)),
  CHECK (daily_time IS NULL OR start_date IS NOT NULL),
  CHECK (end_date IS NULL OR end_date >= start_date),
  CHECK (num_nonnulls(prescription_item_id, appointment_id, task_id) =
         CASE WHEN reminder_type = 'custom' THEN 0 ELSE 1 END),
  CHECK ((reminder_type = 'medicine') = (prescription_item_id IS NOT NULL)),
  CHECK ((reminder_type = 'appointment') = (appointment_id IS NOT NULL)),
  CHECK ((reminder_type = 'follow_up') = (task_id IS NOT NULL))
);

CREATE TABLE reminder_deliveries (
  delivery_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  reminder_id     uuid NOT NULL REFERENCES reminders ON DELETE CASCADE,
  scheduled_for   timestamptz NOT NULL,
  status          delivery_status NOT NULL DEFAULT 'pending',
  sent_at         timestamptz,
  acknowledged_at timestamptz,
  UNIQUE (reminder_id, scheduled_for)
);

CREATE TABLE notifications (
  notification_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id         uuid NOT NULL REFERENCES users,
  title           text NOT NULL,
  body            text NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  read_at         timestamptz
);


/* ==================== 9. LIBRARY, ALERTS, AUDIT =================== */
CREATE TABLE articles (
  article_id  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  slug        text NOT NULL UNIQUE,
  category_id smallint REFERENCES symptom_categories
);

CREATE TABLE article_versions (
  article_version_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  article_id   uuid NOT NULL REFERENCES articles,
  version_no   int  NOT NULL CHECK (version_no > 0),
  status       article_status NOT NULL DEFAULT 'draft',
  author_id    uuid NOT NULL REFERENCES users,
  reviewer_id  uuid REFERENCES users,
  published_at timestamptz,
  UNIQUE (article_id, version_no),
  CHECK (reviewer_id IS DISTINCT FROM author_id),
  CHECK (status NOT IN ('published','retired') OR (reviewer_id IS NOT NULL AND published_at IS NOT NULL))
);
CREATE UNIQUE INDEX one_published_version_per_article
  ON article_versions (article_id) WHERE status = 'published';

CREATE TABLE article_translations (
  article_version_id uuid NOT NULL REFERENCES article_versions ON DELETE CASCADE,
  language           language_code NOT NULL,
  title              text NOT NULL,
  body               text NOT NULL,
  search_vector      tsvector GENERATED ALWAYS AS
                       (to_tsvector('simple', title || ' ' || body)) STORED,
  PRIMARY KEY (article_version_id, language)
);
CREATE INDEX article_search ON article_translations USING gin (search_vector);

CREATE TABLE article_sources (
  source_id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  article_version_id uuid NOT NULL REFERENCES article_versions ON DELETE CASCADE,
  title              text NOT NULL,
  publisher          text,
  url                text
);

CREATE TABLE assistant_queries (
  query_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id       uuid NOT NULL REFERENCES users,
  mode          assistant_mode NOT NULL,
  question_text text NOT NULL,
  response_text text,
  model_id      smallint REFERENCES ai_models,
  created_at    timestamptz NOT NULL DEFAULT now(),
  confirmed_at  timestamptz,
  CHECK (confirmed_at IS NULL OR (mode = 'own_words_summary' AND confirmed_at >= created_at))
);

CREATE TABLE assistant_citations (
  query_id           uuid NOT NULL REFERENCES assistant_queries ON DELETE CASCADE,
  article_version_id uuid NOT NULL REFERENCES article_versions,
  PRIMARY KEY (query_id, article_version_id)
);

CREATE TABLE alerts (
  alert_id   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  alert_type text NOT NULL CHECK (alert_type IN ('emergency_symptom','extraction_failure','security','content','other')),
  urgency    urgency_level NOT NULL,
  message    text NOT NULL,
  patient_id uuid REFERENCES patients,
  intake_id  uuid REFERENCES symptom_intakes,
  status     alert_status NOT NULL DEFAULT 'open',
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (intake_id IS NULL OR patient_id IS NOT NULL),
  FOREIGN KEY (intake_id, patient_id) REFERENCES symptom_intakes (intake_id, patient_id)
);

CREATE TABLE alert_actions (
  action_id  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  alert_id   uuid NOT NULL REFERENCES alerts,
  new_status alert_status NOT NULL CHECK (new_status <> 'open'),
  acted_by   uuid NOT NULL REFERENCES users,
  note       text,
  acted_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE audit_logs (                    -- append only
  log_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  actor_id    uuid,
  action      text NOT NULL,
  table_name  text NOT NULL,
  record_key  text,
  details     jsonb NOT NULL DEFAULT '{}',   -- changed column names, never clinical values
  occurred_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

/* ---------- Indexes for common lookups ---------- */
CREATE INDEX ON user_sessions (user_id);
CREATE INDEX ON account_tokens (user_id);
CREATE INDEX ON patient_history (patient_id);
CREATE INDEX ON patient_consents (patient_id, consent_type, consent_id DESC);
CREATE INDEX ON facilities (locality_id, facility_type);
CREATE INDEX ON doctor_specialties (specialty_id);
CREATE INDEX ON practice_locations (doctor_id);
CREATE INDEX ON practice_locations (locality_id);
CREATE INDEX ON appointment_slots (doctor_id, starts_at);
CREATE INDEX ON appointments (patient_id, booked_at DESC);
CREATE INDEX ON symptom_intakes (patient_id, started_at DESC);
CREATE INDEX ON intake_messages (intake_id, message_id);
CREATE INDEX ON medical_files (patient_id, uploaded_at DESC);
CREATE INDEX ON document_extractions (status);
CREATE INDEX ON consultations (patient_id, consulted_at DESC);
CREATE INDEX ON consultations (doctor_id);
CREATE INDEX ON follow_up_tasks (patient_id, status, due_date);
CREATE INDEX ON record_shares (doctor_id, patient_id);
CREATE INDEX ON prescriptions (patient_id, issued_on DESC);
CREATE INDEX ON prescription_items (prescription_id);
CREATE INDEX ON lab_reports (patient_id, report_date);
CREATE INDEX ON lab_results (report_id);
CREATE INDEX ON vital_readings (patient_id, vital_type, measured_at);
CREATE INDEX ON reminders (patient_id) WHERE is_active;
CREATE INDEX ON reminder_deliveries (scheduled_for) WHERE status = 'pending';
CREATE INDEX ON notifications (user_id, created_at DESC);
CREATE INDEX ON alerts (status, urgency);
CREATE INDEX ON audit_logs (table_name, record_key);


/* ================== 10. FUNCTIONS AND PROCEDURES ==================
   SECURITY DEFINER routines bypass row-level security, so every one of
   them checks the caller itself. The actor is never passed as a
   parameter: it always comes from current_app_user().               */

/* ---------- Who is calling, and what may they do ---------- */
CREATE FUNCTION current_app_user() RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
  SELECT user_id FROM users
   WHERE user_id = nullif(current_setting('aurore.user_id', true), '')::uuid AND status = 'active'
$$;

CREATE FUNCTION require_user() RETURNS uuid
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE v uuid := current_app_user();
BEGIN
  IF v IS NULL OR NOT EXISTS (SELECT 1 FROM users WHERE user_id = v AND status = 'active') THEN
    RAISE EXCEPTION 'Sign-in required' USING ERRCODE = '28000';
  END IF;
  RETURN v;
END $$;

CREATE FUNCTION has_permission(p_code text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
  SELECT EXISTS (
    SELECT 1 FROM users u
      JOIN user_roles ur       USING (user_id)
      JOIN role_permissions rp USING (role_id)
      JOIN permissions p       USING (permission_id)
     WHERE u.user_id = current_app_user() AND u.status = 'active'
       AND p.permission_code = p_code)
$$;

CREATE PROCEDURE require_permission(p_code text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
BEGIN
  IF NOT has_permission(p_code) THEN
    RAISE EXCEPTION 'Permission denied: %', p_code USING ERRCODE = '42501';
  END IF;
END $$;

CREATE FUNCTION is_verified_doctor() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
  SELECT EXISTS (SELECT 1 FROM doctors d JOIN users u ON u.user_id = d.doctor_id
                  WHERE d.doctor_id = current_app_user()
                    AND d.verification_status = 'verified' AND u.status = 'active')
$$;

/* Active share of the whole record with the calling doctor */
CREATE FUNCTION has_full_share(p_patient uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
  SELECT is_verified_doctor() AND EXISTS (
    SELECT 1 FROM record_shares
     WHERE patient_id = p_patient AND doctor_id = current_app_user()
       AND scope = 'full_record' AND revoked_at IS NULL AND expires_at > now())
$$;

CREATE FUNCTION can_view_record(p_patient uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
  SELECT p_patient = current_app_user() OR has_full_share(p_patient)
$$;

/* Basic profile (not the record): any share or appointment links them */
CREATE FUNCTION doctor_is_linked(p_patient uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
  SELECT is_verified_doctor() AND (
    EXISTS (SELECT 1 FROM record_shares
             WHERE patient_id = p_patient AND doctor_id = current_app_user()
               AND revoked_at IS NULL AND expires_at > now())
    OR EXISTS (SELECT 1 FROM appointments a JOIN appointment_slots s USING (slot_id)
                WHERE a.patient_id = p_patient AND s.doctor_id = current_app_user()
                  AND a.status IN ('requested','confirmed','completed')))
$$;

CREATE FUNCTION can_view_intake(p_intake uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
  SELECT EXISTS (
    SELECT 1 FROM symptom_intakes i
     WHERE i.intake_id = p_intake AND (
       can_view_record(i.patient_id)
       OR (is_verified_doctor() AND EXISTS (
             SELECT 1 FROM record_share_items si JOIN record_shares s USING (share_id)
              WHERE si.intake_id = i.intake_id AND s.doctor_id = current_app_user()
                AND s.revoked_at IS NULL AND s.expires_at > now()))))
$$;

CREATE FUNCTION can_view_file(p_file uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
  SELECT EXISTS (
    SELECT 1 FROM medical_files f
     WHERE f.file_id = p_file AND f.deleted_at IS NULL AND (
       can_view_record(f.patient_id)
       OR (is_verified_doctor() AND EXISTS (
             SELECT 1 FROM record_share_items si JOIN record_shares s USING (share_id)
              WHERE si.file_id = f.file_id AND s.doctor_id = current_app_user()
                AND s.revoked_at IS NULL AND s.expires_at > now()))))
$$;

CREATE FUNCTION manages_slot(p_slot uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
  SELECT EXISTS (
    SELECT 1 FROM appointment_slots s JOIN practice_locations pl USING (practice_location_id)
    JOIN users u ON u.user_id = current_app_user() AND u.status = 'active'
     WHERE s.slot_id = p_slot AND (
       (s.doctor_id = current_app_user() AND is_verified_doctor())
       OR EXISTS (SELECT 1 FROM facility_staff fs
                   WHERE fs.facility_id = pl.facility_id
                     AND fs.user_id = current_app_user() AND fs.is_active)))
$$;

CREATE FUNCTION has_consent(p_patient uuid, p_type consent_type) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
  SELECT coalesce((SELECT is_granted FROM patient_consents
                    WHERE patient_id = p_patient AND consent_type = p_type
                    ORDER BY consent_id DESC LIMIT 1), false)
$$;

CREATE FUNCTION has_own_care_consent() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
  SELECT has_consent(current_app_user(), 'care_features')
$$;

/* ---------- Accounts ---------- */
CREATE FUNCTION create_user(p_email citext, p_phone text, p_password_hash text,
                            p_full_name text, p_role text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE v uuid;
BEGIN
  INSERT INTO users (email, phone, password_hash, full_name)
  VALUES (p_email, p_phone, p_password_hash, p_full_name) RETURNING user_id INTO v;
  INSERT INTO user_roles (user_id, role_id)
  SELECT v, role_id FROM roles WHERE role_code = p_role;
  IF NOT FOUND THEN RAISE EXCEPTION 'Unknown account role' USING ERRCODE = '22023'; END IF;
  RETURN v;
END $$;   -- internal: not granted to the app

CREATE FUNCTION register_patient(p_email citext, p_phone text, p_password_hash text,
                                 p_full_name text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE v uuid;
BEGIN
  v := create_user(p_email, p_phone, p_password_hash, p_full_name, 'patient');
  INSERT INTO patients (patient_id) VALUES (v);
  RETURN v;
END $$;

CREATE FUNCTION register_doctor(p_email citext, p_phone text, p_password_hash text,
                                p_full_name text, p_license text, p_qualifications text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE v uuid;
BEGIN
  v := create_user(p_email, p_phone, p_password_hash, p_full_name, 'doctor');
  INSERT INTO doctors (doctor_id, license_number, qualifications)
  VALUES (v, p_license, p_qualifications);     -- starts as 'pending'
  RETURN v;
END $$;

/* The server verifies the password itself, then reports the outcome. */
CREATE PROCEDURE record_login_attempt(p_user uuid, p_success boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
BEGIN
  IF p_success THEN
    UPDATE users SET failed_login_count = 0, locked_until = NULL, last_login_at = now()
     WHERE user_id = p_user;
  ELSE
    UPDATE users SET failed_login_count = failed_login_count + 1,
           locked_until = CASE WHEN failed_login_count + 1 >= 5
                               THEN now() + interval '15 minutes' ELSE locked_until END
     WHERE user_id = p_user;
  END IF;
END $$;

CREATE FUNCTION reset_password(p_token_hash text, p_new_password_hash text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE v uuid;
BEGIN
  UPDATE account_tokens SET used_at = now()
   WHERE token_hash = p_token_hash AND purpose = 'reset_password'
     AND used_at IS NULL AND expires_at > now()
  RETURNING user_id INTO v;
  IF v IS NULL THEN RETURN false; END IF;
  UPDATE users SET password_hash = p_new_password_hash, failed_login_count = 0, locked_until = NULL
   WHERE user_id = v;
  UPDATE user_sessions SET revoked_at = now() WHERE user_id = v AND revoked_at IS NULL;
  RETURN true;
END $$;

/* ---------- Consent ---------- */
CREATE PROCEDURE record_consent(p_type consent_type, p_granted boolean, p_policy_version text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
BEGIN
  INSERT INTO patient_consents (patient_id, consent_type, is_granted, policy_version)
  VALUES (require_user(), p_type, p_granted, p_policy_version);
END $$;

/* ---------- Symptom intake ---------- */
CREATE FUNCTION start_intake(p_category smallint, p_complaint text, p_language language_code)
RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE v_patient uuid := require_user(); v_version int; v_id uuid;
BEGIN
  IF NOT has_consent(v_patient, 'care_features') THEN
    RAISE EXCEPTION 'Care-feature consent is required before symptom intake';
  END IF;
  SELECT pv.protocol_version_id INTO v_version
    FROM protocol_versions pv
    JOIN protocols p ON p.protocol_id = pv.protocol_id
    JOIN symptom_categories c ON c.category_id = p.category_id
   WHERE p.category_id = p_category AND c.is_active AND pv.status = 'active'
   ORDER BY pv.published_at DESC, pv.protocol_version_id DESC LIMIT 1;
  IF v_version IS NULL THEN RAISE EXCEPTION 'No active protocol for this category'; END IF;

  INSERT INTO symptom_intakes (patient_id, category_id, protocol_version_id, model_id, language, chief_complaint)
  VALUES (v_patient, p_category, v_version,
          (SELECT model_id FROM ai_models WHERE purpose = 'questioning' AND is_active
            ORDER BY model_id DESC LIMIT 1),
          p_language, p_complaint)
  RETURNING intake_id INTO v_id;
  RETURN v_id;
END $$;

/* Next question to ask: unanswered or not yet clear, in protocol order */
CREATE FUNCTION next_intake_question(p_intake uuid)
RETURNS TABLE (question_id int, text_en text, text_bn text, answer_type answer_type,
               choices jsonb, needs_clarification boolean)
LANGUAGE sql STABLE AS $$
  SELECT q.question_id, q.text_en, q.text_bn, q.answer_type, q.choices, a.clarity IS NOT NULL
    FROM aurore.symptom_intakes i
    JOIN aurore.protocol_questions q USING (protocol_version_id)
    LEFT JOIN aurore.intake_answers a ON a.intake_id = i.intake_id AND a.question_id = q.question_id
   WHERE i.intake_id = p_intake AND i.status = 'in_progress' AND i.completed_at IS NULL
     AND (a.question_id IS NULL OR (q.is_required AND a.clarity <> 'clear'))
   ORDER BY q.display_order LIMIT 1
$$;

CREATE PROCEDURE confirm_intake(p_intake uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
BEGIN
  UPDATE symptom_intakes SET
         status = CASE WHEN status = 'awaiting_confirmation' THEN 'completed'::intake_status ELSE status END,
         completed_at = now()
   WHERE intake_id = p_intake AND patient_id = require_user() AND completed_at IS NULL
     AND status IN ('awaiting_confirmation', 'escalated_emergency')
     AND EXISTS (SELECT 1 FROM intake_summaries s WHERE s.intake_id = p_intake);
  IF NOT FOUND THEN RAISE EXCEPTION 'Intake is not ready to be confirmed'; END IF;
  UPDATE intake_summaries SET patient_confirmed_at = now() WHERE intake_id = p_intake;
END $$;

/* ---------- Doctor discovery ---------- */
CREATE FUNCTION search_doctors(p_specialty smallint,
                               p_locality int DEFAULT NULL,
                               p_urgency urgency_level DEFAULT 'routine',
                               p_limit int DEFAULT 20)
RETURNS TABLE (doctor_id uuid, full_name text, qualifications text, practice_location_id uuid,
               chamber_address text, contact_phone text, contact_email citext,
               consultation_fee numeric, next_free_slot timestamptz, relevance numeric)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
  SELECT d.doctor_id, u.full_name, d.qualifications, pl.practice_location_id,
         pl.chamber_address, pl.contact_phone, pl.contact_email, pl.consultation_fee, f.next_free,
         round((
           /* locality: same area > same district > same division */
           CASE WHEN l.locality_id = me.locality_id THEN 40
                WHEN l.district = me.district AND l.division = me.division THEN 25
                WHEN l.division = me.division THEN 10 ELSE 0 END
           /* expertise */
           + CASE WHEN ds.is_primary THEN 30 ELSE 15 END
           + least(coalesce(extract(year FROM age(d.practising_since)), 0), 20)
           /* severity: the more urgent, the more an early slot counts */
           + CASE WHEN f.next_free IS NULL THEN 0 ELSE
               (CASE p_urgency WHEN 'routine' THEN 10 WHEN 'soon' THEN 25 ELSE 60 END)
               / (1 + extract(epoch FROM f.next_free - now()) / 86400) END
         )::numeric, 2) AS relevance
    FROM doctors d
    JOIN users u               ON u.user_id = d.doctor_id AND u.status = 'active'
    JOIN doctor_specialties ds ON ds.doctor_id = d.doctor_id AND ds.specialty_id = p_specialty
    JOIN practice_locations pl ON pl.doctor_id = d.doctor_id AND pl.is_active
    JOIN localities l          ON l.locality_id = pl.locality_id
    LEFT JOIN localities me    ON me.locality_id = p_locality
    LEFT JOIN LATERAL (
      SELECT min(s.starts_at) AS next_free FROM appointment_slots s
       WHERE s.practice_location_id = pl.practice_location_id AND s.is_open AND s.starts_at > now()
         AND NOT EXISTS (SELECT 1 FROM appointments a
                          WHERE a.slot_id = s.slot_id AND a.status IN ('confirmed','completed','no_show'))
    ) f ON true
   WHERE d.verification_status = 'verified' AND d.accepting_patients
     AND (pl.facility_id IS NULL OR EXISTS (SELECT 1 FROM facilities x
          WHERE x.facility_id = pl.facility_id AND x.is_listed AND x.operational_status <> 'closed'))
   ORDER BY relevance DESC, f.next_free NULLS LAST, u.full_name, d.doctor_id, pl.practice_location_id
   LIMIT least(greatest(coalesce(p_limit, 20), 1), 100)
$$;

CREATE FUNCTION free_slots(p_doctor uuid, p_from timestamptz, p_to timestamptz)
RETURNS SETOF appointment_slots
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
  SELECT s.* FROM appointment_slots s JOIN doctors d USING (doctor_id)
    JOIN users u ON u.user_id = d.doctor_id AND u.status = 'active'
    JOIN practice_locations pl ON pl.practice_location_id = s.practice_location_id AND pl.is_active
    LEFT JOIN facilities f ON f.facility_id = pl.facility_id
   WHERE s.doctor_id = p_doctor AND d.verification_status = 'verified' AND d.accepting_patients AND s.is_open
     AND (pl.facility_id IS NULL OR (f.is_listed AND f.operational_status <> 'closed'))
     AND s.starts_at > now() AND s.starts_at >= p_from AND s.starts_at < p_to
     AND NOT EXISTS (SELECT 1 FROM appointments a
                      WHERE a.slot_id = s.slot_id AND a.status IN ('confirmed','completed','no_show'))
   ORDER BY s.starts_at, s.slot_id
$$;

/* ---------- Sharing ---------- */
CREATE FUNCTION share_record(p_doctor uuid, p_scope share_scope, p_days int DEFAULT 30,
                             p_files uuid[] DEFAULT '{}', p_intakes uuid[] DEFAULT '{}',
                             p_appointment uuid DEFAULT NULL) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE v_patient uuid := require_user(); v_id uuid;
BEGIN
  IF p_days IS NULL OR p_days NOT BETWEEN 1 AND 365
     OR (p_scope = 'selected_items' AND coalesce(cardinality(p_files), 0) + coalesce(cardinality(p_intakes), 0) = 0)
     OR (p_scope = 'full_record' AND coalesce(cardinality(p_files), 0) + coalesce(cardinality(p_intakes), 0) > 0) THEN
    RAISE EXCEPTION 'Choose a valid share duration and scope' USING ERRCODE = '22023';
  END IF;
  IF p_appointment IS NOT NULL AND NOT EXISTS (
     SELECT 1 FROM appointments a JOIN appointment_slots s USING (slot_id)
     WHERE a.appointment_id = p_appointment AND a.patient_id = v_patient AND s.doctor_id = p_doctor) THEN
    RAISE EXCEPTION 'Appointment does not match this share' USING ERRCODE = '23514';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM doctors WHERE doctor_id = p_doctor AND verification_status = 'verified') THEN
    RAISE EXCEPTION 'Records can only be shared with a verified doctor';
  END IF;
  INSERT INTO record_shares (patient_id, doctor_id, scope, appointment_id, expires_at)
  VALUES (v_patient, p_doctor, p_scope, p_appointment, now() + make_interval(days => p_days))
  RETURNING share_id INTO v_id;
  /* composite foreign keys reject anything that is not this patient's own */
  INSERT INTO record_share_items (share_id, patient_id, file_id)
  SELECT v_id, v_patient, unnest(p_files);
  INSERT INTO record_share_items (share_id, patient_id, intake_id)
  SELECT v_id, v_patient, unnest(p_intakes);
  RETURN v_id;
END $$;

CREATE PROCEDURE revoke_share(p_share uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
BEGIN
  UPDATE record_shares SET revoked_at = now()
   WHERE share_id = p_share AND patient_id = require_user() AND revoked_at IS NULL;
  IF NOT FOUND THEN RAISE EXCEPTION 'Share not found'; END IF;
END $$;

/* ---------- Appointments ---------- */
CREATE FUNCTION book_appointment(p_slot uuid, p_reason text DEFAULT NULL,
                                 p_intake uuid DEFAULT NULL) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE v_patient uuid := require_user(); v_slot record; v_id uuid;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM patients WHERE patient_id = v_patient) THEN
    RAISE EXCEPTION 'Only patients can book';
  END IF;
  /* row lock: concurrent bookings of the same slot wait in line */
  SELECT s.*, pl.auto_confirm, pl.is_active, d.verification_status, d.accepting_patients
    INTO v_slot
    FROM appointment_slots s
    JOIN practice_locations pl USING (practice_location_id)
    JOIN doctors d ON d.doctor_id = s.doctor_id
    JOIN users u ON u.user_id = d.doctor_id AND u.status = 'active'
    LEFT JOIN facilities f ON f.facility_id = pl.facility_id
   WHERE s.slot_id = p_slot
     AND (pl.facility_id IS NULL OR (f.is_listed AND f.operational_status <> 'closed'))
     FOR UPDATE OF s;
  IF NOT FOUND OR NOT v_slot.is_open OR NOT v_slot.is_active OR v_slot.starts_at <= now()
     OR v_slot.verification_status <> 'verified' OR NOT v_slot.accepting_patients THEN
    RAISE EXCEPTION 'This slot is not available';
  END IF;
  IF EXISTS (SELECT 1 FROM appointments
              WHERE slot_id = p_slot AND status IN ('confirmed','completed','no_show')) THEN
    RAISE EXCEPTION 'This slot has already been booked' USING ERRCODE = '23505';
  END IF;

  INSERT INTO appointments (slot_id, patient_id, intake_id, status, reason)
  VALUES (p_slot, v_patient, p_intake,
          CASE WHEN v_slot.auto_confirm THEN 'confirmed'::appointment_status ELSE 'requested' END,
          p_reason)
  RETURNING appointment_id INTO v_id;

  /* attaching an intake shares that intake (only) with this doctor */
  IF p_intake IS NOT NULL THEN
    PERFORM share_record(v_slot.doctor_id, 'selected_items', 30, '{}', ARRAY[p_intake], v_id);
  END IF;
  RETURN v_id;
END $$;

CREATE PROCEDURE change_appointment_status(p_appointment uuid, p_new appointment_status,
                                           p_reason text DEFAULT NULL)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE v_user uuid := require_user(); v appointments;
BEGIN
  SELECT * INTO v FROM appointments WHERE appointment_id = p_appointment FOR UPDATE;
  IF NOT FOUND OR NOT (manages_slot(v.slot_id) OR (v.patient_id = v_user AND p_new = 'cancelled')) THEN
    RAISE EXCEPTION 'Not allowed to change this appointment' USING ERRCODE = '42501';
  END IF;
  IF p_new = 'confirmed' AND v.status = 'requested' THEN
    -- Serialize confirmation with bookings and slot changes.
    PERFORM 1 FROM appointment_slots WHERE slot_id = v.slot_id FOR UPDATE;
    IF NOT EXISTS (
      SELECT 1 FROM free_slots(
        (SELECT doctor_id FROM appointment_slots WHERE slot_id = v.slot_id),
        now(), 'infinity'::timestamptz) s WHERE s.slot_id = v.slot_id
    ) THEN RAISE EXCEPTION 'This slot is not available' USING ERRCODE = '23514'; END IF;
  END IF;
  UPDATE appointments SET status = p_new,
         cancellation_reason = CASE WHEN p_new IN ('cancelled','rejected') THEN p_reason END
   WHERE appointment_id = p_appointment;
END $$;

/* ---------- Consultations ---------- */
CREATE PROCEDURE finalize_consultation(p_consultation uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE v consultations;
BEGIN
  SELECT * INTO v FROM consultations
   WHERE consultation_id = p_consultation AND doctor_id = require_user() AND status = 'draft'
     FOR UPDATE;
  IF NOT FOUND OR NOT is_verified_doctor() THEN RAISE EXCEPTION 'No draft consultation to finalise'; END IF;
  UPDATE consultations SET status = 'final', finalized_at = now() WHERE consultation_id = p_consultation;
  IF v.appointment_id IS NOT NULL THEN
    UPDATE appointments SET status = 'completed'
     WHERE appointment_id = v.appointment_id AND status = 'confirmed';
  END IF;
  INSERT INTO notifications (user_id, title, body)
  VALUES (v.patient_id, 'Consultation notes ready', 'Your doctor has added notes and care instructions.');
END $$;

/* ---------- Documents: patient confirms what OCR read ----------
   p_data for a prescription:
     {"prescriber":"..","issued_on":"2026-12-01",
      "items":[{"medicine_name":"..","dose_amount":500,"dose_unit":"mg",
                "frequency_text":"1+0+1","start_date":"..","end_date":".."}]}
   for a lab report:
     {"title":"..","lab_name":"..","report_date":"..",
      "results":[{"test_name":"..","value_numeric":1.2,"unit":"..",
                  "reference_low":0.5,"reference_high":1.5}]}            */
CREATE FUNCTION confirm_extraction(p_extraction uuid, p_data jsonb) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE v_patient uuid := require_user(); v_file medical_files; v_id uuid;
BEGIN
  IF jsonb_typeof(p_data) IS DISTINCT FROM 'object' THEN
    RAISE EXCEPTION 'Reviewed extraction must be a JSON object' USING ERRCODE = '22023';
  END IF;
  SELECT f.* INTO v_file
    FROM document_extractions e JOIN medical_files f USING (file_id)
   WHERE e.extraction_id = p_extraction AND e.status = 'needs_review'
     AND f.patient_id = v_patient AND f.deleted_at IS NULL
     FOR UPDATE OF e;
  IF NOT FOUND THEN RAISE EXCEPTION 'Nothing to confirm'; END IF;

  IF v_file.file_kind = 'prescription' THEN
    IF jsonb_typeof(p_data->'items') IS DISTINCT FROM 'array' OR jsonb_array_length(p_data->'items') = 0 THEN
      RAISE EXCEPTION 'A reviewed prescription needs at least one item' USING ERRCODE = '22023';
    END IF;
    INSERT INTO prescriptions (patient_id, prescriber_name, file_id, extraction_id, issued_on)
    VALUES (v_patient, p_data->>'prescriber', v_file.file_id, p_extraction, (p_data->>'issued_on')::date)
    RETURNING prescription_id INTO v_id;
    INSERT INTO prescription_items (prescription_id, medicine_name, dose_amount, dose_unit,
                                    frequency_text, instructions, start_date, end_date)
    SELECT v_id, x.medicine_name, x.dose_amount, x.dose_unit, x.frequency_text,
           x.instructions, x.start_date, x.end_date
      FROM jsonb_to_recordset(p_data->'items') AS x(medicine_name text, dose_amount numeric,
           dose_unit text, frequency_text text, instructions text, start_date date, end_date date);
  ELSIF v_file.file_kind = 'lab_report' THEN
    IF jsonb_typeof(p_data->'results') IS DISTINCT FROM 'array' OR jsonb_array_length(p_data->'results') = 0 THEN
      RAISE EXCEPTION 'A reviewed report needs at least one result' USING ERRCODE = '22023';
    END IF;
    INSERT INTO lab_reports (patient_id, file_id, extraction_id, title, lab_name, report_date)
    VALUES (v_patient, v_file.file_id, p_extraction, p_data->>'title', p_data->>'lab_name',
            (p_data->>'report_date')::date)
    RETURNING report_id INTO v_id;
    INSERT INTO lab_results (report_id, test_name, value_numeric, value_text, unit,
                             reference_low, reference_high)
    SELECT v_id, x.test_name, x.value_numeric, x.value_text, x.unit, x.reference_low, x.reference_high
      FROM jsonb_to_recordset(p_data->'results') AS x(test_name text, value_numeric numeric,
           value_text text, unit text, reference_low numeric, reference_high numeric);
  ELSE
    RAISE EXCEPTION 'This file type has no structured record workflow' USING ERRCODE = '22023';
  END IF;

  UPDATE document_extractions SET status = 'confirmed', reviewed_data = p_data,
         reviewed_by = v_patient, reviewed_at = now()
   WHERE extraction_id = p_extraction;
  RETURN v_id;
END $$;

/* ---------- Reminders (run by the worker, e.g. every 5 minutes) ---------- */
CREATE FUNCTION generate_due_reminders(p_window interval DEFAULT '15 minutes') RETURNS int
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE v_count int;
BEGIN
  IF p_window IS NULL OR p_window <= interval '0' OR p_window > interval '1 hour' THEN
    RAISE EXCEPTION 'Choose a reminder window between zero and one hour' USING ERRCODE = '22023';
  END IF;
  INSERT INTO reminder_deliveries (reminder_id, scheduled_for)
  SELECT r.reminder_id, t.due_at
    FROM reminders r
    JOIN users u ON u.user_id = r.patient_id AND u.status = 'active'
    CROSS JOIN LATERAL (
      SELECT r.remind_at AS due_at WHERE r.remind_at IS NOT NULL
      UNION ALL
      SELECT (d::date + r.daily_time) AT TIME ZONE u.time_zone
        FROM generate_series((now() AT TIME ZONE u.time_zone)::date - 1,
                             (now() AT TIME ZONE u.time_zone)::date + 1, interval '1 day') d
       WHERE r.daily_time IS NOT NULL AND d::date >= r.start_date
         AND (r.end_date IS NULL OR d::date <= r.end_date)
    ) t
   WHERE r.is_active AND t.due_at > now() - p_window AND t.due_at <= now() + p_window
  ON CONFLICT (reminder_id, scheduled_for) DO NOTHING;
  GET DIAGNOSTICS v_count = ROW_COUNT;
  RETURN v_count;
END $$;

/* ---------- Administration ---------- */
CREATE PROCEDURE grant_role(p_user uuid, p_role text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
BEGIN
  CALL require_permission('roles.manage');
  INSERT INTO user_roles (user_id, role_id, granted_by)
  SELECT p_user, role_id, current_app_user() FROM roles WHERE role_code = p_role
  ON CONFLICT DO NOTHING;
END $$;

CREATE PROCEDURE revoke_role(p_user uuid, p_role text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
BEGIN
  CALL require_permission('roles.manage');
  DELETE FROM user_roles ur USING roles r
   WHERE r.role_id = ur.role_id AND ur.user_id = p_user AND r.role_code = p_role;
END $$;

CREATE PROCEDURE set_account_status(p_user uuid, p_status account_status)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
BEGIN
  CALL require_permission('users.manage');
  UPDATE users SET status = p_status WHERE user_id = p_user;
  IF p_status <> 'active' THEN
    UPDATE user_sessions SET revoked_at = now() WHERE user_id = p_user AND revoked_at IS NULL;
  END IF;
END $$;

CREATE PROCEDURE verify_doctor(p_doctor uuid, p_decision verification_status, p_note text DEFAULT NULL)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
BEGIN
  CALL require_permission('doctors.verify');
  IF p_doctor = current_app_user() THEN RAISE EXCEPTION 'You cannot verify yourself'; END IF;
  UPDATE doctors SET verification_status = p_decision WHERE doctor_id = p_doctor;
  IF NOT FOUND THEN RAISE EXCEPTION 'Doctor not found'; END IF;
  INSERT INTO doctor_verifications (doctor_id, decision, decided_by, note)
  VALUES (p_doctor, p_decision, current_app_user(), p_note);
END $$;

CREATE PROCEDURE set_facility_status(p_facility uuid, p_status operational_status, p_note text DEFAULT NULL)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
BEGIN
  PERFORM require_user();
  IF NOT (has_permission('facilities.manage') OR EXISTS (
            SELECT 1 FROM facility_staff WHERE facility_id = p_facility
               AND user_id = require_user() AND is_active)) THEN
    RAISE EXCEPTION 'Not allowed' USING ERRCODE = '42501';
  END IF;
  UPDATE facilities SET operational_status = p_status, status_note = p_note,
         status_updated_at = now(), status_updated_by = current_app_user()
   WHERE facility_id = p_facility;
  IF NOT FOUND THEN RAISE EXCEPTION 'Facility not found' USING ERRCODE = 'P0002'; END IF;
END $$;

CREATE PROCEDURE publish_protocol_version(p_version int)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE v_protocol smallint;
BEGIN
  CALL require_permission('protocols.manage');
  SELECT protocol_id INTO v_protocol FROM protocol_versions
   WHERE protocol_version_id = p_version AND status = 'draft' FOR UPDATE;
  IF v_protocol IS NULL OR NOT EXISTS
       (SELECT 1 FROM protocol_questions WHERE protocol_version_id = p_version) THEN
    RAISE EXCEPTION 'Only a draft version with questions can be published';
  END IF;
  PERFORM 1 FROM protocols WHERE protocol_id = v_protocol FOR UPDATE;
  UPDATE protocol_versions SET status = 'retired' WHERE protocol_id = v_protocol AND status = 'active';
  UPDATE protocol_versions SET status = 'active', published_by = current_app_user(), published_at = now()
   WHERE protocol_version_id = p_version;
END $$;

CREATE PROCEDURE publish_article_version(p_version uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE v article_versions;
BEGIN
  CALL require_permission('articles.review');
  SELECT * INTO v FROM article_versions
   WHERE article_version_id = p_version AND status = 'in_review' FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Version is not in review'; END IF;
  PERFORM 1 FROM articles WHERE article_id = v.article_id FOR UPDATE;
  IF v.author_id = current_app_user() THEN RAISE EXCEPTION 'Authors cannot review their own article'; END IF;
  IF (SELECT count(*) FROM article_translations WHERE article_version_id = p_version) < 2
     OR NOT EXISTS (SELECT 1 FROM article_sources WHERE article_version_id = p_version) THEN
    RAISE EXCEPTION 'English, Bengali and at least one source are required';
  END IF;
  UPDATE article_versions SET status = 'retired'
   WHERE article_id = v.article_id AND status = 'published';
  UPDATE article_versions SET status = 'published', reviewer_id = current_app_user(), published_at = now()
   WHERE article_version_id = p_version;
END $$;

/* The only source the library assistant may retrieve from */
CREATE FUNCTION search_articles(p_query text, p_language language_code, p_limit int DEFAULT 5)
RETURNS TABLE (article_version_id uuid, slug text, title text, body text, score real)
LANGUAGE sql STABLE AS $$
  SELECT v.article_version_id, a.slug, t.title, t.body,
         ts_rank(t.search_vector, plainto_tsquery('simple', p_query))
    FROM aurore.article_translations t
    JOIN aurore.article_versions v USING (article_version_id)
    JOIN aurore.articles a         USING (article_id)
   WHERE v.status = 'published' AND t.language = p_language
     AND t.search_vector @@ plainto_tsquery('simple', p_query)
  ORDER BY 5 DESC, a.slug LIMIT least(greatest(coalesce(p_limit, 5), 1), 50)
$$;

CREATE PROCEDURE handle_alert(p_alert uuid, p_status alert_status, p_note text DEFAULT NULL)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
BEGIN
  CALL require_permission('alerts.review');
  UPDATE alerts SET status = p_status
   WHERE alert_id = p_alert AND status <> 'dismissed' AND p_status <> 'open';
  IF NOT FOUND THEN RAISE EXCEPTION 'Alert cannot be changed'; END IF;
  INSERT INTO alert_actions (alert_id, new_status, acted_by, note)
  VALUES (p_alert, p_status, current_app_user(), p_note);
END $$;


/* ============================ 11. TRIGGERS ======================== */
CREATE FUNCTION trg_touch_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN NEW.updated_at := now(); RETURN NEW; END $$;
CREATE TRIGGER users_touch    BEFORE UPDATE ON users    FOR EACH ROW EXECUTE FUNCTION trg_touch_updated_at();
CREATE TRIGGER patients_touch BEFORE UPDATE ON patients FOR EACH ROW EXECUTE FUNCTION trg_touch_updated_at();

CREATE FUNCTION trg_validate_time_zone() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_timezone_names WHERE name = NEW.time_zone) THEN
    RAISE EXCEPTION 'Choose a known time zone' USING ERRCODE = '22023';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER validate_time_zone BEFORE INSERT OR UPDATE OF time_zone ON users
  FOR EACH ROW EXECUTE FUNCTION trg_validate_time_zone();

CREATE FUNCTION trg_forbid_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION '% is append-only', TG_TABLE_NAME; END $$;
CREATE TRIGGER audit_is_permanent   BEFORE UPDATE OR DELETE ON audit_logs
  FOR EACH ROW EXECUTE FUNCTION trg_forbid_change();
CREATE TRIGGER consent_is_permanent BEFORE UPDATE OR DELETE ON patient_consents
  FOR EACH ROW EXECUTE FUNCTION trg_forbid_change();

/* Audit: who changed which row and which columns */
CREATE FUNCTION trg_audit() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE o jsonb := '{}'; n jsonb := '{}'; r jsonb; cols jsonb;
BEGIN
  IF TG_OP <> 'INSERT' THEN o := to_jsonb(OLD); END IF;
  IF TG_OP <> 'DELETE' THEN n := to_jsonb(NEW); END IF;
  r := CASE WHEN TG_OP = 'DELETE' THEN o ELSE n END;
  SELECT coalesce(jsonb_agg(k), '[]') INTO cols
    FROM jsonb_object_keys(r) k WHERE TG_OP = 'UPDATE' AND o->k IS DISTINCT FROM n->k;
  INSERT INTO audit_logs (actor_id, action, table_name, record_key, details)
  VALUES (current_app_user(), TG_OP, TG_TABLE_NAME, r->>TG_ARGV[0],
          jsonb_build_object('changed', cols));
  RETURN NULL;
END $$;

DO $$
DECLARE t text[];
BEGIN
  FOREACH t SLICE 1 IN ARRAY ARRAY[
    ['user_roles','user_id'], ['doctors','doctor_id'], ['facilities','facility_id'],
    ['symptom_categories','category_id'], ['protocol_versions','protocol_version_id'],
    ['article_versions','article_version_id'], ['record_shares','share_id'],
    ['appointments','appointment_id'], ['consultations','consultation_id'],
    ['prescriptions','prescription_id'], ['patient_consents','consent_id'],
    ['alerts','alert_id'], ['medical_files','file_id']]
  LOOP
    EXECUTE format('CREATE TRIGGER %I AFTER INSERT OR UPDATE OR DELETE ON aurore.%I
                    FOR EACH ROW EXECUTE FUNCTION aurore.trg_audit(%L)', t[1]||'_audit', t[1], t[2]);
  END LOOP;
  FOREACH t SLICE 1 IN ARRAY ARRAY[['users','user_id']] LOOP
    EXECUTE 'CREATE TRIGGER users_audit AFTER UPDATE OF status, password_hash, email, phone
             ON aurore.users FOR EACH ROW EXECUTE FUNCTION aurore.trg_audit(''user_id'')';
  END LOOP;
END $$;

/* Appointment rules: allowed moves, history, notification, reminders */
CREATE FUNCTION trg_appointment_rules() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
BEGIN
  IF (NEW.slot_id, NEW.patient_id, NEW.intake_id) IS DISTINCT FROM (OLD.slot_id, OLD.patient_id, OLD.intake_id) THEN
    RAISE EXCEPTION 'Cancel and rebook instead of moving an appointment';
  END IF;
  IF NEW.status <> OLD.status AND NOT (
       (OLD.status = 'requested' AND NEW.status IN ('confirmed','rejected','cancelled'))
    OR (OLD.status = 'confirmed' AND NEW.status IN ('completed','cancelled','no_show'))) THEN
    RAISE EXCEPTION 'Appointment cannot go from % to %', OLD.status, NEW.status;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER appointment_rules BEFORE UPDATE ON appointments
  FOR EACH ROW EXECUTE FUNCTION trg_appointment_rules();

CREATE FUNCTION trg_appointment_effects() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE v_start timestamptz; v_doctor uuid; v_old appointment_status;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    IF NEW.status = OLD.status THEN RETURN NULL; END IF;
    v_old := OLD.status;
  END IF;
  SELECT starts_at, doctor_id INTO v_start, v_doctor FROM appointment_slots WHERE slot_id = NEW.slot_id;

  INSERT INTO appointment_status_history (appointment_id, old_status, new_status, changed_by)
  VALUES (NEW.appointment_id, v_old, NEW.status, current_app_user());

  INSERT INTO notifications (user_id, title, body)
  SELECT x, 'Appointment ' || NEW.status,
         'Appointment at ' || to_char(v_start AT TIME ZONE u.time_zone, 'DD Mon YYYY HH24:MI') || ' is ' || NEW.status
    FROM unnest(ARRAY[NEW.patient_id, v_doctor]) x JOIN users u ON u.user_id = x;

  IF NEW.status = 'confirmed' AND v_start - interval '24 hours' > now() THEN
    INSERT INTO reminders (patient_id, reminder_type, title, appointment_id, remind_at)
    VALUES (NEW.patient_id, 'appointment', 'Appointment tomorrow', NEW.appointment_id,
            v_start - interval '24 hours');
  ELSIF NEW.status IN ('cancelled','rejected','completed','no_show') THEN
    UPDATE reminders SET is_active = false WHERE appointment_id = NEW.appointment_id;
  END IF;
  IF NEW.status IN ('cancelled','rejected') THEN
    UPDATE record_shares SET revoked_at = now()
     WHERE appointment_id = NEW.appointment_id AND revoked_at IS NULL;
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER appointment_effects AFTER INSERT OR UPDATE ON appointments
  FOR EACH ROW EXECUTE FUNCTION trg_appointment_effects();

/* A slot with a live booking cannot be moved or closed */
CREATE FUNCTION trg_protect_booked_slot() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
BEGIN
  IF NEW IS DISTINCT FROM OLD AND EXISTS (
    SELECT 1 FROM appointments WHERE slot_id = OLD.slot_id
    AND status IN ('requested','confirmed','completed','no_show')
  ) THEN
    RAISE EXCEPTION 'Cancel the bookings on this slot first';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER protect_booked_slot BEFORE UPDATE ON appointment_slots
  FOR EACH ROW EXECUTE FUNCTION trg_protect_booked_slot();

/* Persisted answers must belong to a writable intake and match the configured answer type. */
CREATE FUNCTION trg_validate_intake_answer() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE q protocol_questions; i symptom_intakes; v_value text; v_multi jsonb;
BEGIN
  SELECT * INTO i FROM symptom_intakes WHERE intake_id = NEW.intake_id FOR UPDATE;
  IF NOT FOUND OR i.status NOT IN ('in_progress','escalated_emergency') OR i.completed_at IS NOT NULL THEN
    RAISE EXCEPTION 'Intake does not accept answers' USING ERRCODE = '23514';
  END IF;
  IF NOT has_consent(i.patient_id, 'care_features') THEN
    RAISE EXCEPTION 'Care-feature consent is required' USING ERRCODE = '42501';
  END IF;
  SELECT * INTO q FROM protocol_questions WHERE question_id = NEW.question_id
    AND protocol_version_id = NEW.protocol_version_id AND protocol_version_id = i.protocol_version_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Question does not belong to this intake protocol' USING ERRCODE = '23514';
  END IF;
  IF NEW.source_message_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM intake_messages WHERE message_id = NEW.source_message_id
      AND intake_id = NEW.intake_id AND sender = 'patient'
  ) THEN RAISE EXCEPTION 'An answer source must be a patient message in the same intake' USING ERRCODE = '23514'; END IF;
  IF NEW.clarity <> 'clear' THEN RETURN NEW; END IF;
  v_value := btrim(NEW.answer_text);
  IF v_value = '' THEN
    RAISE EXCEPTION 'Clear answers cannot be empty' USING ERRCODE = '22023';
  END IF;
  CASE q.answer_type
    WHEN 'yes_no' THEN
      IF lower(v_value) NOT IN ('yes','no') THEN RAISE EXCEPTION 'Expected yes or no' USING ERRCODE = '22023'; END IF;
    WHEN 'number' THEN
      IF v_value !~ '^-?[0-9]+(\.[0-9]+)?$' THEN RAISE EXCEPTION 'Expected a number' USING ERRCODE = '22023'; END IF;
    WHEN 'date' THEN
      IF v_value !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' THEN RAISE EXCEPTION 'Expected an ISO date' USING ERRCODE = '22023'; END IF;
      PERFORM v_value::date;
    WHEN 'single_choice' THEN
      IF NOT q.choices ? v_value THEN RAISE EXCEPTION 'Unknown choice' USING ERRCODE = '22023'; END IF;
    WHEN 'multi_choice' THEN
      v_multi := v_value::jsonb;
      IF jsonb_typeof(v_multi) IS DISTINCT FROM 'array' OR jsonb_array_length(v_multi) = 0 OR
        EXISTS (SELECT 1 FROM jsonb_array_elements(v_multi) choice
                WHERE jsonb_typeof(choice) <> 'string' OR NOT q.choices @> jsonb_build_array(choice)) THEN
        RAISE EXCEPTION 'Expected an array of allowed choices' USING ERRCODE = '22023';
      END IF;
    ELSE NULL;
  END CASE;
  RETURN NEW;
END $$;
CREATE TRIGGER validate_intake_answer BEFORE INSERT OR UPDATE ON intake_answers
  FOR EACH ROW EXECUTE FUNCTION trg_validate_intake_answer();

/* Red-flag rules run on the normalized answer, independent of the model. */
CREATE FUNCTION trg_check_red_flags() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE f protocol_red_flags; v_patient uuid; v_hit boolean; v_num numeric;
BEGIN
  IF NEW.clarity = 'clear' AND btrim(NEW.answer_text) ~ '^-?[0-9]+(\.[0-9]+)?$' THEN
    v_num := btrim(NEW.answer_text)::numeric;
  END IF;
  FOR f IN SELECT * FROM protocol_red_flags WHERE question_id = NEW.question_id LOOP
    v_hit := CASE f.operator
      WHEN 'equals'   THEN lower(btrim(NEW.answer_text)) = lower(f.match_value)
      WHEN 'contains' THEN position(lower(f.match_value) IN lower(NEW.answer_text)) > 0
      WHEN 'at_least' THEN v_num >= f.match_value::numeric
      WHEN 'at_most'  THEN v_num <= f.match_value::numeric END;
    IF v_hit THEN
      INSERT INTO intake_red_flag_hits (intake_id, red_flag_id)
      VALUES (NEW.intake_id, f.red_flag_id) ON CONFLICT DO NOTHING;
      IF FOUND THEN
        UPDATE symptom_intakes SET urgency = 'emergency', status = 'escalated_emergency'
         WHERE intake_id = NEW.intake_id RETURNING patient_id INTO v_patient;
        INSERT INTO alerts (alert_type, urgency, message, patient_id, intake_id)
        VALUES ('emergency_symptom', 'emergency', f.description, v_patient, NEW.intake_id);
      END IF;
    END IF;
  END LOOP;
  RETURN NEW;
END $$;
CREATE TRIGGER check_red_flags AFTER INSERT OR UPDATE ON intake_answers
  FOR EACH ROW EXECUTE FUNCTION trg_check_red_flags();

/* The AI may raise urgency but never lower an emergency */
CREATE FUNCTION trg_keep_emergency() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.urgency = 'emergency' THEN NEW.urgency := 'emergency'; END IF;
  IF OLD.status = 'escalated_emergency' THEN NEW.status := 'escalated_emergency'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER keep_emergency BEFORE UPDATE ON symptom_intakes
  FOR EACH ROW EXECUTE FUNCTION trg_keep_emergency();

/* A summary needs every required question answered clearly (except emergencies) */
CREATE FUNCTION trg_summary_ready() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE i symptom_intakes;
BEGIN
  SELECT * INTO i FROM symptom_intakes WHERE intake_id = NEW.intake_id FOR UPDATE;
  IF NOT FOUND OR i.status NOT IN ('in_progress','awaiting_confirmation','escalated_emergency')
     OR i.completed_at IS NOT NULL OR NOT has_consent(i.patient_id, 'care_features') THEN
    RAISE EXCEPTION 'Intake is not eligible for a summary' USING ERRCODE = '23514';
  END IF;
  IF TG_OP = 'UPDATE' AND OLD.patient_confirmed_at IS NOT NULL THEN
    RAISE EXCEPTION 'Confirmed intake summaries are immutable' USING ERRCODE = '23514';
  END IF;
  IF i.status <> 'escalated_emergency' THEN
    IF EXISTS (SELECT 1 FROM protocol_questions q
                 LEFT JOIN intake_answers a ON a.question_id = q.question_id AND a.intake_id = i.intake_id
                WHERE q.protocol_version_id = i.protocol_version_id AND q.is_required
                  AND a.clarity IS DISTINCT FROM 'clear') THEN
      RAISE EXCEPTION 'Required questions are still unanswered or unclear';
    END IF;
    UPDATE symptom_intakes SET status = 'awaiting_confirmation' WHERE intake_id = i.intake_id;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER summary_ready BEFORE INSERT OR UPDATE OF summary_text, structured_data, model_id ON intake_summaries
  FOR EACH ROW EXECUTE FUNCTION trg_summary_ready();

/* Final consultations are read-only; drafts cannot change hands */
CREATE FUNCTION trg_protect_consultation() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
BEGIN
  IF TG_OP <> 'INSERT' AND OLD.status = 'final' THEN
    RAISE EXCEPTION 'A final consultation cannot be edited; add an amendment';
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  IF TG_OP = 'UPDATE' AND (NEW.doctor_id, NEW.patient_id) <> (OLD.doctor_id, OLD.patient_id) THEN
    RAISE EXCEPTION 'Doctor and patient cannot be changed';
  END IF;
  IF NEW.appointment_id IS NOT NULL AND NOT EXISTS (
       SELECT 1 FROM appointments a JOIN appointment_slots s USING (slot_id)
        WHERE a.appointment_id = NEW.appointment_id AND s.doctor_id = NEW.doctor_id
          AND a.status IN ('confirmed','completed')) THEN
    RAISE EXCEPTION 'Appointment does not belong to this doctor or is not confirmed';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER protect_consultation BEFORE INSERT OR UPDATE OR DELETE ON consultations
  FOR EACH ROW EXECUTE FUNCTION trg_protect_consultation();

CREATE FUNCTION trg_follow_up_reminder() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
BEGIN
  IF TG_OP = 'INSERT' AND NEW.status = 'open' THEN
    INSERT INTO reminders (patient_id, reminder_type, title, task_id, remind_at)
    SELECT NEW.patient_id, 'follow_up', NEW.description, NEW.task_id,
           (NEW.due_date + time '09:00') AT TIME ZONE u.time_zone
      FROM users u WHERE u.user_id = NEW.patient_id;
  ELSIF NEW.status <> 'open' THEN
    UPDATE reminders SET is_active = false WHERE task_id = NEW.task_id;
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER follow_up_reminder AFTER INSERT OR UPDATE OF status ON follow_up_tasks
  FOR EACH ROW EXECUTE FUNCTION trg_follow_up_reminder();

CREATE FUNCTION trg_check_medicine_reminder() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
BEGIN
  IF NEW.prescription_item_id IS NOT NULL AND NOT EXISTS (
       SELECT 1 FROM prescription_items i JOIN prescriptions p USING (prescription_id)
        WHERE i.item_id = NEW.prescription_item_id AND p.patient_id = NEW.patient_id) THEN
    RAISE EXCEPTION 'Medicine belongs to another patient';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER check_medicine_reminder BEFORE INSERT OR UPDATE ON reminders
  FOR EACH ROW EXECUTE FUNCTION trg_check_medicine_reminder();

/* Published protocol and article content is frozen */
CREATE FUNCTION trg_freeze_protocol() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE r jsonb; v_status protocol_status;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    IF TG_TABLE_NAME = 'protocol_questions'
       AND to_jsonb(NEW)->>'protocol_version_id' IS DISTINCT FROM to_jsonb(OLD)->>'protocol_version_id'
       OR TG_TABLE_NAME = 'protocol_red_flags'
       AND to_jsonb(NEW)->>'question_id' IS DISTINCT FROM to_jsonb(OLD)->>'question_id' THEN
      RAISE EXCEPTION 'Protocol content cannot be moved between parents' USING ERRCODE = '23514';
    END IF;
  END IF;
  r := CASE WHEN TG_OP = 'DELETE' THEN to_jsonb(OLD) ELSE to_jsonb(NEW) END;
  IF TG_TABLE_NAME = 'protocol_questions' THEN
    SELECT status INTO v_status FROM protocol_versions
     WHERE protocol_version_id = (r->>'protocol_version_id')::int FOR SHARE;
  ELSE
    SELECT v.status INTO v_status FROM protocol_questions q
      JOIN protocol_versions v USING (protocol_version_id)
     WHERE q.question_id = (r->>'question_id')::int FOR SHARE OF v;
  END IF;
  IF v_status <> 'draft' THEN RAISE EXCEPTION 'Published protocols are frozen; create a new version'; END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER freeze_questions BEFORE INSERT OR UPDATE OR DELETE ON protocol_questions
  FOR EACH ROW EXECUTE FUNCTION trg_freeze_protocol();
CREATE TRIGGER freeze_red_flags BEFORE INSERT OR UPDATE OR DELETE ON protocol_red_flags
  FOR EACH ROW EXECUTE FUNCTION trg_freeze_protocol();

CREATE FUNCTION trg_freeze_article() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE v_id uuid;
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.article_version_id <> OLD.article_version_id THEN
    RAISE EXCEPTION 'Article content cannot be moved between versions' USING ERRCODE = '23514';
  END IF;
  IF TG_OP = 'DELETE' THEN v_id := OLD.article_version_id; ELSE v_id := NEW.article_version_id; END IF;
  IF EXISTS (SELECT 1 FROM article_versions WHERE article_version_id = v_id
                AND status <> 'draft' FOR SHARE) THEN
    RAISE EXCEPTION 'Articles under review or published are frozen; create a draft version';
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER freeze_translations BEFORE INSERT OR UPDATE OR DELETE ON article_translations
  FOR EACH ROW EXECUTE FUNCTION trg_freeze_article();
CREATE TRIGGER freeze_sources BEFORE INSERT OR UPDATE OR DELETE ON article_sources
  FOR EACH ROW EXECUTE FUNCTION trg_freeze_article();

CREATE FUNCTION trg_cite_published_only() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM assistant_queries WHERE query_id = NEW.query_id AND mode = 'library_retrieval') THEN
    RAISE EXCEPTION 'Only library retrieval queries can have article citations' USING ERRCODE = '23514';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM article_versions
                  WHERE article_version_id = NEW.article_version_id AND status = 'published') THEN
    RAISE EXCEPTION 'The assistant may only cite published articles';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER cite_published_only BEFORE INSERT ON assistant_citations
  FOR EACH ROW EXECUTE FUNCTION trg_cite_published_only();

CREATE FUNCTION trg_confirm_own_summary() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.confirmed_at IS NOT NULL OR NEW.confirmed_at IS NULL THEN
    RAISE EXCEPTION 'Summary confirmation is a one-way action' USING ERRCODE = '23514';
  END IF;
  IF TG_TABLE_NAME = 'assistant_queries'
     AND (to_jsonb(OLD)->>'mode' <> 'own_words_summary' OR to_jsonb(OLD)->>'response_text' IS NULL) THEN
    RAISE EXCEPTION 'There is no draft patient summary to confirm' USING ERRCODE = '23514';
  END IF;
  NEW.confirmed_at := clock_timestamp();
  RETURN NEW;
END $$;
CREATE TRIGGER confirm_record_summary BEFORE UPDATE OF confirmed_at ON record_summaries
  FOR EACH ROW EXECUTE FUNCTION trg_confirm_own_summary();
CREATE TRIGGER confirm_assistant_summary BEFORE UPDATE OF confirmed_at ON assistant_queries
  FOR EACH ROW EXECUTE FUNCTION trg_confirm_own_summary();

CREATE FUNCTION trg_protect_model_output() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
DECLARE expected_purpose ai_purpose := TG_ARGV[0]::ai_purpose;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    IF TG_TABLE_NAME = 'document_extractions' AND to_jsonb(OLD)->>'reviewed_at' IS NOT NULL THEN
      RAISE EXCEPTION 'Reviewed extractions are immutable' USING ERRCODE = '23514';
    END IF;
    IF TG_TABLE_NAME = 'assistant_queries' AND to_jsonb(OLD)->>'confirmed_at' IS NOT NULL THEN
      RAISE EXCEPTION 'Confirmed summaries are immutable' USING ERRCODE = '23514';
    END IF;
  END IF;
  IF NEW.model_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM ai_models WHERE model_id = NEW.model_id AND purpose = expected_purpose
  ) THEN RAISE EXCEPTION 'Model purpose does not match the stored output' USING ERRCODE = '23514'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER intake_model_purpose BEFORE INSERT OR UPDATE OF model_id ON symptom_intakes
  FOR EACH ROW EXECUTE FUNCTION trg_protect_model_output('questioning');
CREATE TRIGGER intake_summary_model_purpose BEFORE INSERT OR UPDATE OF model_id ON intake_summaries
  FOR EACH ROW EXECUTE FUNCTION trg_protect_model_output('questioning');
CREATE TRIGGER document_model_purpose BEFORE INSERT OR UPDATE ON document_extractions
  FOR EACH ROW EXECUTE FUNCTION trg_protect_model_output('document_extraction');
CREATE TRIGGER record_summary_model_purpose BEFORE INSERT OR UPDATE OF model_id ON record_summaries
  FOR EACH ROW EXECUTE FUNCTION trg_protect_model_output('summarisation');
CREATE TRIGGER assistant_model_purpose BEFORE INSERT OR UPDATE OF response_text, model_id ON assistant_queries
  FOR EACH ROW EXECUTE FUNCTION trg_protect_model_output('library_assistant');

/* ============ 12. VIEWS, SECURITY, GRANTS, SEED DATA ============== */
CREATE VIEW current_consents WITH (security_invoker = true) AS
  SELECT DISTINCT ON (patient_id, consent_type)
         patient_id, consent_type, is_granted, policy_version, recorded_at
    FROM patient_consents ORDER BY patient_id, consent_type, consent_id DESC;

CREATE VIEW facility_directory AS
  SELECT f.facility_id, f.name, f.facility_type, l.division, l.district, l.area_name,
         f.address, f.phone, f.email, f.website, f.operational_status, f.status_note,
         f.status_updated_at, f.is_demo, true AS confirm_before_travel,
         (SELECT array_agg(s.name_en ORDER BY s.name_en)
            FROM facility_services fs JOIN services s USING (service_id)
           WHERE fs.facility_id = f.facility_id) AS services,
         (SELECT array_agg(s.name_bn ORDER BY s.name_en)
            FROM facility_services fs JOIN services s USING (service_id)
           WHERE fs.facility_id = f.facility_id) AS services_bn
    FROM facilities f JOIN localities l USING (locality_id)
   WHERE f.is_listed;

/* Read boundary for the API and future retrieval workers. */
CREATE VIEW published_library AS
  SELECT a.slug, v.article_version_id, v.published_at, t.language, t.title, t.body, t.search_vector,
         coalesce((SELECT jsonb_agg(jsonb_build_object('title', s.title, 'publisher', s.publisher, 'url', s.url)
                                    ORDER BY s.title, s.source_id)
                     FROM article_sources s WHERE s.article_version_id = v.article_version_id), '[]') AS sources
    FROM articles a JOIN article_versions v USING (article_id)
    JOIN article_translations t USING (article_version_id)
   WHERE v.status = 'published';

/* Consenting patients only, no identifiers, groups under 10 hidden */
CREATE FUNCTION symptom_count_report()
RETURNS TABLE (month timestamptz, category_code text, district text, urgency urgency_level, intake_count bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, aurore, pg_temp AS $$
  SELECT date_trunc('month', i.started_at, 'Asia/Dhaka'), c.category_code, l.district, i.urgency,
         count(*) AS intake_count
    FROM symptom_intakes i
    JOIN symptom_categories c USING (category_id)
    JOIN patients p           USING (patient_id)
    LEFT JOIN localities l    ON l.locality_id = p.locality_id
   WHERE has_consent(i.patient_id, 'anonymous_analytics')
   GROUP BY 1,2,3,4
  HAVING count(DISTINCT i.patient_id) >= 10
$$;
CREATE VIEW analytics_symptom_counts AS SELECT * FROM symptom_count_report();

/* ---------- Row-level security ---------- */
DO $$
DECLARE t text;
BEGIN
  FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'aurore'
  LOOP EXECUTE format('ALTER TABLE aurore.%I ENABLE ROW LEVEL SECURITY', t); END LOOP;

  /* public reference data: everyone reads, permission holders write */
  FOR t IN SELECT * FROM unnest(ARRAY[
      'localities:reference.manage','specialties:reference.manage','services:reference.manage',
      'medicines:reference.manage','ai_models:reference.manage',
      'symptom_categories:protocols.manage','category_specialties:protocols.manage',
      'protocols:protocols.manage',
      'protocol_questions:protocols.manage','protocol_red_flags:protocols.manage',
      'facility_services:facilities.manage',
      'roles:roles.manage','permissions:roles.manage','role_permissions:roles.manage'])
  LOOP
    EXECUTE format('CREATE POLICY read_all ON aurore.%I FOR SELECT USING (true)', split_part(t,':',1));
    EXECUTE format('CREATE POLICY manage ON aurore.%I USING (aurore.has_permission(%L))
                    WITH CHECK (aurore.has_permission(%L))',
                   split_part(t,':',1), split_part(t,':',2), split_part(t,':',2));
  END LOOP;

  /* patient-owned data that the patient edits and a full share can read */
  FOREACH t IN ARRAY ARRAY['patient_history','patient_allergies','vital_readings']
  LOOP
    EXECUTE format('CREATE POLICY view_record ON aurore.%I FOR SELECT USING (aurore.can_view_record(patient_id))', t);
    EXECUTE format('CREATE POLICY own_write ON aurore.%I USING (patient_id = aurore.current_app_user())
                    WITH CHECK (patient_id = aurore.current_app_user())', t);
  END LOOP;
END $$;

/* identity */
CREATE POLICY read_users   ON users FOR SELECT TO aurore_app USING (user_id = current_app_user());
CREATE POLICY auth_users   ON users FOR SELECT TO aurore_auth USING (true);
CREATE POLICY auth_sessions ON user_sessions TO aurore_auth USING (true) WITH CHECK (true);
CREATE POLICY auth_tokens   ON account_tokens TO aurore_auth USING (true) WITH CHECK (true);
CREATE POLICY update_self  ON users FOR UPDATE USING (user_id = current_app_user());
CREATE POLICY read_own     ON user_roles FOR SELECT USING (user_id = current_app_user() OR has_permission('users.manage'));
CREATE POLICY read_protocol_versions ON protocol_versions FOR SELECT USING (status <> 'draft' OR has_permission('protocols.manage'));
CREATE POLICY draft_protocol_version ON protocol_versions FOR INSERT WITH CHECK (
  has_permission('protocols.manage') AND created_by = current_app_user() AND status = 'draft'
  AND published_by IS NULL AND published_at IS NULL);

/* patients */
CREATE POLICY view_profile ON patients FOR SELECT
  USING (patient_id = current_app_user() OR doctor_is_linked(patient_id));
CREATE POLICY edit_profile ON patients FOR UPDATE USING (patient_id = current_app_user());
CREATE POLICY own_consents ON patient_consents FOR SELECT USING (patient_id = current_app_user());
CREATE POLICY read_record_summary ON record_summaries FOR SELECT
  USING (patient_id = current_app_user() OR (confirmed_at IS NOT NULL AND has_full_share(patient_id)));
CREATE POLICY confirm_record_summary ON record_summaries FOR UPDATE
  USING (patient_id = current_app_user()) WITH CHECK (patient_id = current_app_user());

/* providers */
CREATE POLICY view_doctors ON doctors FOR SELECT
  USING (verification_status = 'verified' OR doctor_id = current_app_user() OR has_permission('doctors.verify'));
CREATE POLICY edit_self    ON doctors FOR UPDATE USING (doctor_id = current_app_user());
CREATE POLICY read_all     ON doctor_specialties FOR SELECT USING (true);
CREATE POLICY own_write    ON doctor_specialties USING (doctor_id = current_app_user())
  WITH CHECK (doctor_id = current_app_user());
CREATE POLICY view_history ON doctor_verifications FOR SELECT
  USING (doctor_id = current_app_user() OR has_permission('doctors.verify'));
CREATE POLICY read_all     ON practice_locations FOR SELECT USING (
  doctor_id = current_app_user() OR has_permission('doctors.verify')
  OR (is_active AND EXISTS (SELECT 1 FROM doctors d WHERE d.doctor_id = practice_locations.doctor_id AND d.verification_status = 'verified')
      AND (facility_id IS NULL OR EXISTS (SELECT 1 FROM facilities f WHERE f.facility_id = practice_locations.facility_id AND f.is_listed))));
CREATE POLICY own_write    ON practice_locations USING (doctor_id = current_app_user())
  WITH CHECK (doctor_id = current_app_user());
CREATE POLICY read_all     ON appointment_slots FOR SELECT USING (
  doctor_id = current_app_user() OR manages_slot(slot_id) OR
  (is_open AND starts_at > now() AND EXISTS (
    SELECT 1 FROM practice_locations pl WHERE pl.practice_location_id = appointment_slots.practice_location_id)));
CREATE POLICY own_write    ON appointment_slots USING (doctor_id = current_app_user() AND is_verified_doctor())
  WITH CHECK (doctor_id = current_app_user() AND is_verified_doctor());
CREATE POLICY view_staff   ON facility_staff FOR SELECT
  USING (user_id = current_app_user() OR has_permission('facilities.manage'));
CREATE POLICY manage_staff ON facility_staff USING (has_permission('facilities.manage'))
  WITH CHECK (has_permission('facilities.manage'));
CREATE POLICY read_facilities ON facilities FOR SELECT USING (is_listed OR has_permission('facilities.manage'));
CREATE POLICY manage_facilities ON facilities USING (has_permission('facilities.manage'))
  WITH CHECK (has_permission('facilities.manage'));

/* intake: the app writes only the patient's own messages and images; the worker writes AI output */
CREATE POLICY view_intake  ON symptom_intakes FOR SELECT
  USING (patient_id = current_app_user() OR can_view_intake(intake_id));
CREATE POLICY view_msgs    ON intake_messages FOR SELECT USING (can_view_intake(intake_id));
CREATE POLICY send_msg     ON intake_messages FOR INSERT WITH CHECK (
  sender = 'patient' AND EXISTS (SELECT 1 FROM symptom_intakes i
     WHERE i.intake_id = intake_messages.intake_id AND i.patient_id = current_app_user()
       AND i.status IN ('in_progress','escalated_emergency') AND i.completed_at IS NULL
       AND has_own_care_consent()));
CREATE POLICY view_answers ON intake_answers FOR SELECT USING (can_view_intake(intake_id));
CREATE POLICY view_hits    ON intake_red_flag_hits FOR SELECT USING (can_view_intake(intake_id));
CREATE POLICY view_summary ON intake_summaries FOR SELECT USING (can_view_intake(intake_id));
CREATE POLICY view_recs    ON intake_specialty_recommendations FOR SELECT USING (can_view_intake(intake_id));
CREATE POLICY view_ifiles  ON intake_files FOR SELECT USING (can_view_intake(intake_id));
CREATE POLICY add_ifiles   ON intake_files FOR INSERT WITH CHECK (patient_id = current_app_user());

/* files and extractions */
CREATE POLICY view_files   ON medical_files FOR SELECT
  USING (patient_id = current_app_user() OR can_view_file(file_id));
CREATE POLICY upload_own   ON medical_files FOR INSERT
  WITH CHECK (patient_id = current_app_user() AND uploaded_by = current_app_user());
CREATE POLICY edit_own     ON medical_files FOR UPDATE USING (patient_id = current_app_user());
CREATE POLICY view_extract ON document_extractions FOR SELECT USING (
  EXISTS (SELECT 1 FROM medical_files f WHERE f.file_id = document_extractions.file_id
    AND f.patient_id = current_app_user() AND f.deleted_at IS NULL));
CREATE POLICY queue_own    ON document_extractions FOR INSERT WITH CHECK (
  status = 'pending' AND EXISTS (SELECT 1 FROM medical_files f
     WHERE f.file_id = document_extractions.file_id AND f.patient_id = current_app_user()
       AND f.deleted_at IS NULL AND f.file_kind IN ('prescription','lab_report')));

/* appointments (changes go through functions) */
CREATE POLICY view_appts   ON appointments FOR SELECT
  USING (patient_id = current_app_user() OR manages_slot(slot_id));
CREATE POLICY view_ahist   ON appointment_status_history FOR SELECT
  USING (EXISTS (SELECT 1 FROM appointments a WHERE a.appointment_id = appointment_status_history.appointment_id));

/* consultations */
CREATE POLICY view_consult ON consultations FOR SELECT USING (
  (doctor_id = current_app_user() AND is_verified_doctor())
  OR (status = 'final' AND can_view_record(patient_id)));
CREATE POLICY write_consult ON consultations FOR INSERT WITH CHECK (
  doctor_id = current_app_user() AND status = 'draft' AND doctor_is_linked(patient_id));
CREATE POLICY edit_consult ON consultations FOR UPDATE
  USING (doctor_id = current_app_user() AND is_verified_doctor() AND status = 'draft')
  WITH CHECK (doctor_id = current_app_user() AND status = 'draft');
CREATE POLICY view_amend   ON consultation_amendments FOR SELECT USING (
  EXISTS (SELECT 1 FROM consultations c WHERE c.consultation_id = consultation_amendments.consultation_id));
CREATE POLICY add_amend    ON consultation_amendments FOR INSERT WITH CHECK (
  author_id = current_app_user() AND is_verified_doctor() AND EXISTS (
    SELECT 1 FROM consultations c WHERE c.consultation_id = consultation_amendments.consultation_id
       AND c.doctor_id = current_app_user() AND c.status = 'final'));
CREATE POLICY view_tasks   ON follow_up_tasks FOR SELECT USING (
  can_view_record(patient_id) OR EXISTS (SELECT 1 FROM consultations c
    WHERE c.consultation_id = follow_up_tasks.consultation_id AND c.doctor_id = current_app_user()));
CREATE POLICY add_tasks    ON follow_up_tasks FOR INSERT WITH CHECK (
  is_verified_doctor() AND EXISTS (SELECT 1 FROM consultations c
    WHERE c.consultation_id = follow_up_tasks.consultation_id AND c.doctor_id = current_app_user()));
CREATE POLICY update_tasks ON follow_up_tasks FOR UPDATE USING (
  patient_id = current_app_user() OR (is_verified_doctor() AND EXISTS (SELECT 1 FROM consultations c
    WHERE c.consultation_id = follow_up_tasks.consultation_id AND c.doctor_id = current_app_user())));

/* sharing */
CREATE POLICY view_shares  ON record_shares FOR SELECT
  USING (patient_id = current_app_user() OR doctor_id = current_app_user());
CREATE POLICY view_items   ON record_share_items FOR SELECT USING (
  EXISTS (SELECT 1 FROM record_shares s WHERE s.share_id = record_share_items.share_id));

/* prescriptions and reports */
CREATE POLICY view_rx      ON prescriptions FOR SELECT USING (
  can_view_record(patient_id) OR doctor_id = current_app_user() OR can_view_file(file_id));
CREATE POLICY patient_rx   ON prescriptions FOR INSERT
  WITH CHECK (patient_id = current_app_user() AND doctor_id IS NULL AND consultation_id IS NULL AND extraction_id IS NULL);
CREATE POLICY doctor_rx    ON prescriptions FOR INSERT WITH CHECK (
  doctor_id = current_app_user() AND is_verified_doctor() AND extraction_id IS NULL AND EXISTS (SELECT 1 FROM consultations c
    WHERE c.consultation_id = prescriptions.consultation_id AND c.doctor_id = current_app_user()
      AND c.status = 'draft'));
CREATE POLICY view_rx_item ON prescription_items FOR SELECT USING (
  EXISTS (SELECT 1 FROM prescriptions p WHERE p.prescription_id = prescription_items.prescription_id));
CREATE POLICY add_rx_item  ON prescription_items FOR INSERT WITH CHECK (
  EXISTS (SELECT 1 FROM prescriptions p WHERE p.prescription_id = prescription_items.prescription_id
     AND ((p.patient_id = current_app_user() AND p.doctor_id IS NULL)
       OR (p.doctor_id = current_app_user() AND EXISTS (SELECT 1 FROM consultations c
             WHERE c.consultation_id = p.consultation_id AND c.status = 'draft')))));
CREATE POLICY view_labs    ON lab_reports FOR SELECT
  USING (can_view_record(patient_id) OR can_view_file(file_id));
CREATE POLICY add_labs     ON lab_reports FOR INSERT WITH CHECK (patient_id = current_app_user() AND extraction_id IS NULL);
CREATE POLICY view_results ON lab_results FOR SELECT USING (
  EXISTS (SELECT 1 FROM lab_reports r WHERE r.report_id = lab_results.report_id));
CREATE POLICY add_results  ON lab_results FOR INSERT WITH CHECK (
  EXISTS (SELECT 1 FROM lab_reports r WHERE r.report_id = lab_results.report_id
             AND r.patient_id = current_app_user()));

/* reminders and notifications */
CREATE POLICY own_reminders ON reminders USING (patient_id = current_app_user())
  WITH CHECK (patient_id = current_app_user());
CREATE POLICY view_deliv    ON reminder_deliveries FOR SELECT USING (
  EXISTS (SELECT 1 FROM reminders r WHERE r.reminder_id = reminder_deliveries.reminder_id));
CREATE POLICY ack_deliv     ON reminder_deliveries FOR UPDATE USING (
  EXISTS (SELECT 1 FROM reminders r WHERE r.reminder_id = reminder_deliveries.reminder_id));
CREATE POLICY own_notes     ON notifications FOR SELECT USING (user_id = current_app_user());
CREATE POLICY mark_read     ON notifications FOR UPDATE USING (user_id = current_app_user());

/* library */
CREATE POLICY read_articles ON articles FOR SELECT USING (true);
CREATE POLICY write_articles ON articles USING (has_permission('articles.write'))
  WITH CHECK (has_permission('articles.write'));
CREATE POLICY read_versions ON article_versions FOR SELECT USING (
  status = 'published' OR has_permission('articles.write') OR has_permission('articles.review'));
CREATE POLICY draft_version ON article_versions FOR INSERT WITH CHECK (
  has_permission('articles.write') AND author_id = current_app_user() AND status = 'draft');
CREATE POLICY edit_version  ON article_versions FOR UPDATE
  USING (author_id = current_app_user() AND status IN ('draft','in_review'))
  WITH CHECK (author_id = current_app_user() AND status IN ('draft','in_review'));
CREATE POLICY read_text     ON article_translations FOR SELECT USING (
  EXISTS (SELECT 1 FROM article_versions v WHERE v.article_version_id = article_translations.article_version_id));
CREATE POLICY write_text    ON article_translations USING (has_permission('articles.write') AND EXISTS (
    SELECT 1 FROM article_versions v WHERE v.article_version_id = article_translations.article_version_id
      AND v.author_id = current_app_user() AND v.status = 'draft'))
  WITH CHECK (has_permission('articles.write') AND EXISTS (
    SELECT 1 FROM article_versions v WHERE v.article_version_id = article_translations.article_version_id
      AND v.author_id = current_app_user() AND v.status = 'draft'));
CREATE POLICY read_sources  ON article_sources FOR SELECT USING (
  EXISTS (SELECT 1 FROM article_versions v WHERE v.article_version_id = article_sources.article_version_id));
CREATE POLICY write_sources ON article_sources USING (has_permission('articles.write') AND EXISTS (
    SELECT 1 FROM article_versions v WHERE v.article_version_id = article_sources.article_version_id
      AND v.author_id = current_app_user() AND v.status = 'draft'))
  WITH CHECK (has_permission('articles.write') AND EXISTS (
    SELECT 1 FROM article_versions v WHERE v.article_version_id = article_sources.article_version_id
      AND v.author_id = current_app_user() AND v.status = 'draft'));
CREATE POLICY own_queries   ON assistant_queries USING (user_id = current_app_user())
  WITH CHECK (user_id = current_app_user());
CREATE POLICY own_citations ON assistant_citations USING (
  EXISTS (SELECT 1 FROM assistant_queries q WHERE q.query_id = assistant_citations.query_id));

/* alerts and audit */
CREATE POLICY review_alerts ON alerts FOR SELECT USING (has_permission('alerts.review'));
CREATE POLICY review_acts   ON alert_actions FOR SELECT USING (has_permission('alerts.review'));
CREATE POLICY read_audit    ON audit_logs FOR SELECT USING (has_permission('audit.read'));

/* ---------- Grants: least privilege ---------- */
REVOKE ALL ON ALL FUNCTIONS  IN SCHEMA aurore FROM PUBLIC;
REVOKE ALL ON ALL PROCEDURES IN SCHEMA aurore FROM PUBLIC;
GRANT USAGE ON SCHEMA aurore TO aurore_app, aurore_worker, aurore_analytics, aurore_auth, aurore_directory;

GRANT SELECT ON ALL TABLES IN SCHEMA aurore TO aurore_app;
REVOKE SELECT ON analytics_symptom_counts, users, user_sessions, account_tokens FROM aurore_app;
GRANT SELECT (user_id, email, phone, full_name, preferred_language, time_zone,
              status, email_verified_at, phone_verified_at, locked_until, last_login_at, created_at)
  ON users TO aurore_app;
GRANT UPDATE (full_name, preferred_language, time_zone) ON users TO aurore_app;

GRANT SELECT ON users TO aurore_auth;
GRANT SELECT ON user_sessions, account_tokens TO aurore_auth;
GRANT INSERT ON user_sessions, account_tokens TO aurore_auth;
GRANT UPDATE (revoked_at) ON user_sessions TO aurore_auth;
GRANT UPDATE (date_of_birth, sex, blood_group, height_cm, locality_id,
              emergency_contact_name, emergency_contact_phone) ON patients TO aurore_app;
GRANT INSERT, UPDATE, DELETE ON patient_history, patient_allergies, vital_readings, reminders,
      doctor_specialties, facility_services, category_specialties,
      article_translations, article_sources TO aurore_app;
GRANT UPDATE (biography, accepting_patients, practising_since) ON doctors TO aurore_app;
GRANT INSERT, UPDATE ON practice_locations, appointment_slots, facility_staff, localities,
      specialties, services, medicines, ai_models, symptom_categories, protocols,
      protocol_questions, protocol_red_flags, articles TO aurore_app;
GRANT INSERT ON facilities TO aurore_app;
GRANT UPDATE (name, facility_type, locality_id, address, phone, email, website, is_listed) ON facilities TO aurore_app;
GRANT INSERT ON protocol_versions, article_versions TO aurore_app;
GRANT UPDATE (status) ON article_versions TO aurore_app;
GRANT DELETE ON protocol_questions, protocol_red_flags TO aurore_app;
GRANT INSERT ON intake_messages, intake_files,
      consultation_amendments, prescriptions, prescription_items, lab_reports, lab_results,
      medical_files TO aurore_app;
GRANT INSERT (file_id) ON document_extractions TO aurore_app;
GRANT INSERT (user_id, mode, question_text), UPDATE (confirmed_at) ON assistant_queries TO aurore_app;
GRANT UPDATE (confirmed_at) ON record_summaries TO aurore_app;
GRANT UPDATE (deleted_at, document_date) ON medical_files TO aurore_app;
GRANT INSERT, UPDATE (notes, diagnosis, care_instructions) ON consultations TO aurore_app;
GRANT INSERT, UPDATE (status, completed_at) ON follow_up_tasks TO aurore_app;
GRANT UPDATE (status, acknowledged_at) ON reminder_deliveries TO aurore_app;
GRANT UPDATE (read_at) ON notifications TO aurore_app;

GRANT EXECUTE ON FUNCTION current_app_user(), has_permission(text), is_verified_doctor(),
  has_full_share(uuid), can_view_record(uuid), doctor_is_linked(uuid), can_view_intake(uuid),
  can_view_file(uuid), manages_slot(uuid), has_own_care_consent(),
  start_intake(smallint,text,language_code), next_intake_question(uuid),
  search_doctors(smallint,int,urgency_level,int), free_slots(uuid,timestamptz,timestamptz),
  share_record(uuid,share_scope,int,uuid[],uuid[],uuid), book_appointment(uuid,text,uuid),
  confirm_extraction(uuid,jsonb), search_articles(text,language_code,int) TO aurore_app;
GRANT EXECUTE ON PROCEDURE record_consent(consent_type,boolean,text), confirm_intake(uuid),
  revoke_share(uuid), change_appointment_status(uuid,appointment_status,text), finalize_consultation(uuid),
  grant_role(uuid,text), revoke_role(uuid,text), set_account_status(uuid,account_status),
  verify_doctor(uuid,verification_status,text), set_facility_status(uuid,operational_status,text),
  publish_protocol_version(int), publish_article_version(uuid), handle_alert(uuid,alert_status,text) TO aurore_app;

/* Credential operations use a separate service role. */
GRANT EXECUTE ON FUNCTION register_patient(citext,text,text,text),
                          register_doctor(citext,text,text,text,text,text),
                          reset_password(text,text) TO aurore_auth;
GRANT EXECUTE ON PROCEDURE record_login_attempt(uuid,boolean) TO aurore_auth;

/* Workers receive task-specific rows and columns and never bypass RLS. */
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['intake_messages','intake_answers','intake_summaries',
      'intake_specialty_recommendations','document_extractions','record_summaries',
      'reminder_deliveries','assistant_queries','assistant_citations']
  LOOP
    EXECUTE format('CREATE POLICY background_job ON aurore.%I TO aurore_worker USING (true) WITH CHECK (true)', t);
  END LOOP;
END $$;
CREATE POLICY worker_intakes ON symptom_intakes FOR SELECT TO aurore_worker USING (true);
CREATE POLICY worker_files ON medical_files FOR SELECT TO aurore_worker USING (deleted_at IS NULL);
CREATE POLICY worker_reminders ON reminders FOR SELECT TO aurore_worker USING (is_active);
GRANT SELECT ON symptom_intakes, intake_messages, intake_answers, intake_summaries,
      intake_specialty_recommendations, medical_files, document_extractions, record_summaries,
      reminders, reminder_deliveries, assistant_queries, assistant_citations, published_library TO aurore_worker;
GRANT SELECT ON protocol_questions, protocol_versions, ai_models, category_specialties TO aurore_worker;
GRANT INSERT (intake_id, sender, content) ON intake_messages TO aurore_worker;
GRANT INSERT ON intake_answers, intake_specialty_recommendations TO aurore_worker;
GRANT UPDATE (answer_text, clarity, clarification_count, source_message_id, answered_at) ON intake_answers TO aurore_worker;
GRANT INSERT (intake_id, summary_text, structured_data, model_id) ON intake_summaries TO aurore_worker;
GRANT INSERT (patient_id, summary_text, model_id) ON record_summaries TO aurore_worker;
GRANT UPDATE (status, model_id, raw_text, extracted_data, error_message) ON document_extractions TO aurore_worker;
GRANT UPDATE (status, sent_at) ON reminder_deliveries TO aurore_worker;
GRANT UPDATE (response_text, model_id) ON assistant_queries TO aurore_worker;
GRANT INSERT ON assistant_citations TO aurore_worker;
GRANT EXECUTE ON FUNCTION generate_due_reminders(interval), next_intake_question(uuid) TO aurore_worker;

GRANT SELECT ON facility_directory, published_library TO aurore_directory;

GRANT SELECT ON analytics_symptom_counts TO aurore_analytics;
GRANT EXECUTE ON FUNCTION symptom_count_report() TO aurore_analytics;

/* ---------- Seed data ---------- */
INSERT INTO roles (role_code, description) VALUES
  ('patient','Uses care features'), ('doctor','Consults patients'),
  ('facility_staff','Maintains a facility'), ('admin','Runs the platform'),
  ('content_reviewer','Writes and reviews articles, handles alerts');

INSERT INTO permissions (permission_code, description) VALUES
  ('users.manage','Suspend or close accounts'), ('roles.manage','Grant and revoke roles'),
  ('doctors.verify','Verify doctors'), ('facilities.manage','Manage facilities'),
  ('reference.manage','Manage lookup data'), ('protocols.manage','Manage categories and protocols'),
  ('articles.write','Draft articles'), ('articles.review','Publish articles'),
  ('alerts.review','Handle alerts'), ('audit.read','Read the audit log');

INSERT INTO role_permissions
SELECT r.role_id, p.permission_id FROM roles r CROSS JOIN permissions p
 WHERE r.role_code = 'admin'
    OR (r.role_code = 'content_reviewer'
        AND p.permission_code IN ('articles.write','articles.review','alerts.review'));

/* First administrator (run once, as the database owner):
     SELECT aurore.create_user('admin@example.com', NULL, '<password hash>', 'First Admin', 'admin');

   Connections should use:  SET search_path = aurore, public;            */
SELECT set_config('search_path', current_setting('aurore.install_search_path'), true);
