import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from psycopg import sql
from sqlalchemy import make_url, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from aurore.db import make_engine
from aurore.main import create_app
from aurore.seed import seed, seed_platform_directory


def execute(db, statement, **params):
    return db.execute(text(statement), params)


def scalar(db, statement, **params):
    return execute(db, statement, **params).scalar_one()


def set_actor(db, actor):
    scalar(db, "SELECT set_config('aurore.user_id', :actor, true)", actor=str(actor))


@pytest.fixture(scope="module")
def platform_engine():
    url = make_url(os.environ["TEST_DATABASE_URL"])
    admin = make_engine(url).execution_options(isolation_level="AUTOCOMMIT")
    database = f"aurore_platform_test_{uuid4().hex}"

    def database_command(statement):
        with admin.connect() as connection, connection.connection.driver_connection.cursor() as cursor:
            cursor.execute(statement.format(sql.Identifier(database)))

    database_command(sql.SQL("CREATE DATABASE {}"))
    engine = make_engine(url.set(database=database))
    try:
        config = Config(Path(__file__).parents[1] / "alembic.ini")
        with engine.connect() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "0006")
        with Session(engine) as db, db.begin():
            seed(db, datetime.now(UTC).date())
        with engine.connect() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
        with Session(engine) as db, db.begin():
            seed_platform_directory(db)
            seed_platform_directory(db)
        yield engine
    finally:
        engine.dispose()
        database_command(sql.SQL("DROP DATABASE {}"))
        admin.dispose()


@pytest.fixture
def db(platform_engine):
    with Session(platform_engine) as db:
        yield db
        db.rollback()


def patient(db):
    return scalar(db, "SELECT aurore.register_patient(CAST(:email AS citext), NULL, 'test-hash', 'Synthetic patient')",
                  email=f"{uuid4()}@example.invalid")


def doctor(db):
    return scalar(db, """SELECT aurore.register_doctor(
        CAST(:email AS citext), NULL, 'test-hash', 'Synthetic doctor', :license, 'QA only')
    """, email=f"{uuid4()}@example.invalid", license=str(uuid4()))


def admin(db):
    return scalar(db, """SELECT aurore.create_user(
        CAST(:email AS citext), NULL, 'test-hash', 'Synthetic administrator', 'admin')
    """, email=f"{uuid4()}@example.invalid")


def create_protocol(db, reviewer):
    key = str(uuid4())
    category = scalar(db, """INSERT INTO aurore.symptom_categories (category_code, name_en, name_bn)
                             VALUES (:key, 'Sample category', 'নমুনা') RETURNING category_id""", key=key)
    protocol = scalar(db, """INSERT INTO aurore.protocols (category_id, name)
                             VALUES (:category, :key) RETURNING protocol_id""", category=category, key=key)
    version = scalar(db, """INSERT INTO aurore.protocol_versions (protocol_id, category_id, version_no)
                            VALUES (:protocol, :category, 1) RETURNING protocol_version_id""",
                     protocol=protocol, category=category)
    question = scalar(db, """INSERT INTO aurore.protocol_questions
              (protocol_version_id, question_key, text_en, text_bn, answer_type, choices, display_order)
              VALUES (:version, 'sample', 'Choose an example', 'একটি উদাহরণ বেছে নিন',
                      'single_choice', '["sample","unsure"]', 0) RETURNING question_id""", version=version)
    set_actor(db, reviewer)
    execute(db, "CALL aurore.publish_protocol_version(:version)", version=version)
    return category, version, question


def test_migration_retains_demo_history_and_facility_api_queries_seeded_rows(platform_engine):
    with TestClient(create_app(platform_engine), base_url="http://localhost",
                    client=("127.0.0.1", 5050), headers={"X-Aurore-Demo": "local"}) as client:
        history = client.get("/api/patients/demo-alex/history")
        assert history.status_code == 200
        assert len(history.json()) == 2
        facilities = client.get("/api/facilities", params={"district": "Dhaka"})
        assert facilities.status_code == 200
        assert len(facilities.json()) == 3
        assert all(f["district"] == "Dhaka" and f["isDemo"] and f["confirmBeforeTravel"] for f in facilities.json())
        assert all(f["operationalStatus"] == "unknown" and f["statusUpdatedAt"] for f in facilities.json())


def test_app_role_only_sees_records_shared_with_current_actor(db):
    owner, other, physician = patient(db), patient(db), doctor(db)
    execute(db, "UPDATE aurore.doctors SET verification_status = 'verified' WHERE doctor_id = :id", id=physician)
    execute(db, """INSERT INTO aurore.patient_history (patient_id, entry_type, title)
                   VALUES (:owner, 'other', 'Owner sample'), (:other, 'other', 'Other sample')""", owner=owner, other=other)
    set_actor(db, owner)
    execute(db, "CALL aurore.record_consent('care_features', true, 'v1')")
    execute(db, "CALL aurore.record_consent('anonymous_analytics', false, 'v1')")
    share = scalar(db, "SELECT aurore.share_record(:doctor, 'full_record')", doctor=physician)
    execute(db, "SET LOCAL ROLE aurore_app")
    assert execute(db, "SELECT patient_id FROM aurore.patient_history").scalars().all() == [owner]
    assert scalar(db, "SELECT aurore.has_own_care_consent()") is True
    assert not scalar(db, """SELECT has_column_privilege(
        current_user, 'aurore.users', 'password_hash', 'SELECT')
    """)
    assert not scalar(db, "SELECT has_table_privilege(current_user, 'aurore.account_tokens', 'SELECT')")
    set_actor(db, physician)
    assert execute(db, "SELECT patient_id FROM aurore.patient_history").scalars().all() == [owner]
    set_actor(db, owner)
    execute(db, "CALL aurore.revoke_share(:id)", id=share)
    set_actor(db, physician)
    assert execute(db, "SELECT patient_id FROM aurore.patient_history").scalars().all() == []


def test_intake_requires_consent_and_valid_protocol_answers(db):
    reviewer, owner = admin(db), patient(db)
    category, version, question = create_protocol(db, reviewer)
    set_actor(db, owner)
    with pytest.raises(DBAPIError), db.begin_nested():
        scalar(db, "SELECT aurore.start_intake(CAST(:category AS smallint), 'Synthetic concern', 'en')", category=category)
    execute(db, "CALL aurore.record_consent('care_features', true, 'v1')")
    execute(db, "CALL aurore.record_consent('anonymous_analytics', false, 'v1')")
    first = scalar(db, "SELECT aurore.start_intake(CAST(:category AS smallint), 'Synthetic concern', 'en')", category=category)
    second = scalar(db, "SELECT aurore.start_intake(CAST(:category AS smallint), 'Another example', 'en')", category=category)
    message = scalar(db, """INSERT INTO aurore.intake_messages (intake_id, sender, content)
                            VALUES (:id, 'patient', 'An example') RETURNING message_id""", id=second)
    answer_sql = """INSERT INTO aurore.intake_answers
        (intake_id, question_id, protocol_version_id, answer_text, clarity, source_message_id)
        VALUES (:id, :question, :version, :answer, CAST(:clarity AS aurore.answer_clarity), :message)"""
    for answer, source in [("sample", message), ("invalid-choice", None)]:
        with pytest.raises(DBAPIError), db.begin_nested():
            execute(db, answer_sql, id=first, question=question, version=version, answer=answer, clarity="clear", message=source)
    execute(db, answer_sql, id=first, question=question, version=version, answer="unclear", clarity="unclear", message=None)
    assert scalar(db, "SELECT needs_clarification FROM aurore.next_intake_question(:id)", id=first) is True
    with pytest.raises(DBAPIError), db.begin_nested():
        execute(db, "INSERT INTO aurore.intake_summaries (intake_id, summary_text) VALUES (:id, 'Example')", id=first)
    execute(db, "UPDATE aurore.intake_answers SET answer_text = 'sample', clarity = 'clear' WHERE intake_id = :id", id=first)
    execute(db, "INSERT INTO aurore.intake_summaries (intake_id, summary_text) VALUES (:id, 'Example')", id=first)
    execute(db, "CALL aurore.confirm_intake(:id)", id=first)
    assert scalar(db, "SELECT status FROM aurore.symptom_intakes WHERE intake_id = :id", id=first) == "completed"
    with pytest.raises(DBAPIError), db.begin_nested():
        execute(db, "UPDATE aurore.intake_answers SET answer_text = 'unsure' WHERE intake_id = :id", id=first)


def test_confirming_extraction_preserves_model_output_and_creates_one_owned_record(db):
    owner, other = patient(db), patient(db)
    file = scalar(db, """INSERT INTO aurore.medical_files
       (patient_id, uploaded_by, file_kind, storage_key, original_name, mime_type, size_bytes, sha256)
       VALUES (:owner, :owner, 'prescription', :key, 'synthetic.pdf', 'application/pdf', 100, repeat('a',64))
       RETURNING file_id""", owner=owner, key=str(uuid4()))
    extraction = scalar(db, """INSERT INTO aurore.document_extractions (file_id, status, extracted_data)
       VALUES (:file, 'needs_review', jsonb_build_object('original',true)) RETURNING extraction_id""", file=file)
    reviewed = '{"issued_on":"2026-01-01","items":[{"medicine_name":"Synthetic example","frequency_text":"QA sample"}]}'
    set_actor(db, other)
    with pytest.raises(DBAPIError), db.begin_nested():
        scalar(db, "SELECT aurore.confirm_extraction(:id, CAST(:payload AS jsonb))", id=extraction, payload=reviewed)
    set_actor(db, owner)
    prescription = scalar(db, "SELECT aurore.confirm_extraction(:id, CAST(:payload AS jsonb))", id=extraction, payload=reviewed)
    assert scalar(db, "SELECT patient_id FROM aurore.prescriptions WHERE prescription_id = :id", id=prescription) == owner
    assert scalar(db, "SELECT extracted_data FROM aurore.document_extractions WHERE extraction_id = :id", id=extraction) == {"original": True}
    assert scalar(db, "SELECT reviewed_data->>'issued_on' FROM aurore.document_extractions WHERE extraction_id = :id", id=extraction) == "2026-01-01"
    with pytest.raises(DBAPIError), db.begin_nested():
        scalar(db, "SELECT aurore.confirm_extraction(:id, CAST(:payload AS jsonb))", id=extraction, payload=reviewed)


def test_concurrent_bookings_confirm_only_one_patient(platform_engine):
    with Session(platform_engine) as db, db.begin():
        first, second, physician = patient(db), patient(db), doctor(db)
        execute(db, "UPDATE aurore.doctors SET verification_status = 'verified' WHERE doctor_id = :doctor", doctor=physician)
        location = scalar(db, """INSERT INTO aurore.practice_locations (doctor_id, locality_id, chamber_address, contact_phone)
            SELECT :doctor, min(locality_id), 'QA facility', '+8801000000000' FROM aurore.localities
            RETURNING practice_location_id""", doctor=physician)
        slot = scalar(db, """INSERT INTO aurore.appointment_slots (doctor_id, practice_location_id, starts_at, ends_at)
            VALUES (:doctor, :location, now() + interval '3 days', now() + interval '3 days 30 minutes')
            RETURNING slot_id""", doctor=physician, location=location)
    barrier = Barrier(2)

    def book(actor):
        try:
            with Session(platform_engine) as db, db.begin():
                set_actor(db, actor)
                execute(db, "SET LOCAL ROLE aurore_app")
                barrier.wait(timeout=5)
                scalar(db, "SELECT aurore.book_appointment(:slot)", slot=slot)
                return "confirmed"
        except DBAPIError as exc:
            return exc.orig.sqlstate

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(book, [first, second]))
    assert sorted(outcomes) == ["23505", "confirmed"]
    with Session(platform_engine) as db:
        assert scalar(db, "SELECT count(*) FROM aurore.appointments WHERE slot_id = :slot AND status = 'confirmed'", slot=slot) == 1
        assert scalar(db, """SELECT count(*) FROM aurore.audit_logs a
            JOIN aurore.appointments b ON a.record_key = b.appointment_id::text
            WHERE b.slot_id = :slot AND a.table_name = 'appointments' AND a.action = 'INSERT'""", slot=slot) == 1


def test_reminder_worker_queues_one_delivery_without_reading_credentials(db):
    owner = patient(db)
    reminder = scalar(db, """INSERT INTO aurore.reminders (patient_id, reminder_type, title, remind_at)
        VALUES (:owner, 'custom', 'QA reminder', now() + interval '2 minutes') RETURNING reminder_id""", owner=owner)
    execute(db, "SET LOCAL ROLE aurore_worker")
    assert not scalar(db, "SELECT has_table_privilege(current_user, 'aurore.users', 'SELECT')")
    assert scalar(db, "SELECT aurore.generate_due_reminders()") >= 1
    scalar(db, "SELECT aurore.generate_due_reminders()")
    assert scalar(db, "SELECT count(*) FROM aurore.reminder_deliveries WHERE reminder_id = :id", id=reminder) == 1


def test_library_api_returns_published_bengali_sources_and_hides_drafts(platform_engine):
    with Session(platform_engine) as db, db.begin():
        author, reviewer = admin(db), admin(db)
        for slug in ("published-example", "draft-example"):
            article = scalar(db, "INSERT INTO aurore.articles (slug) VALUES (:slug) RETURNING article_id", slug=slug)
            version = scalar(db, """INSERT INTO aurore.article_versions (article_id, version_no, author_id)
                      VALUES (:article,1,:author) RETURNING article_version_id""", article=article, author=author)
            execute(db, """INSERT INTO aurore.article_translations (article_version_id, language, title, body)
                VALUES (:version,'en','Sample library entry','Demo scope only'),
                       (:version,'bn','নমুনা নিবন্ধ','এটি একটি উদাহরণ')""", version=version)
            execute(db, """INSERT INTO aurore.article_sources (article_version_id, title, publisher)
                           VALUES (:version, 'Sample source', 'QA')""", version=version)
            if slug == "published-example":
                execute(db, "UPDATE aurore.article_versions SET status = 'in_review' WHERE article_version_id = :id", id=version)
                set_actor(db, reviewer)
                execute(db, "CALL aurore.publish_article_version(:id)", id=version)
                with pytest.raises(DBAPIError), db.begin_nested():
                    execute(db, "UPDATE aurore.article_translations SET body = 'changed' WHERE article_version_id = :id", id=version)
    with TestClient(create_app(platform_engine), base_url="http://localhost",
                    client=("127.0.0.1", 5050), headers={"X-Aurore-Demo": "local"}) as client:
        response = client.get("/api/library/articles", params={"language": "bn", "search": "নমুনা"})
        assert response.status_code == 200
        articles = response.json()
        assert [entry["slug"] for entry in articles] == ["published-example"]
        assert articles[0]["sources"][0]["title"] == "Sample source"
        assert articles[0]["language"] == "bn"
