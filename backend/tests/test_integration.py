from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aurore import models as m
from aurore.main import create_app
from aurore.seed import seed

HISTORY = "/api/patients/demo-alex/history"
HEADERS = {"X-Aurore-Demo": "local"}


def start(client):
    response = client.post("/api/assessments", json={"patientId": "demo-alex"})
    assert response.status_code == 201, response.text
    return response.json()


def answer(client, state, option, question_id=None):
    return client.post(f"/api/assessments/{state['id']}/answers", json={
        "questionId": question_id or state["question"]["id"], "optionValue": option, "revision": state["revision"],
    })


def test_branch_revision_completion_and_restart(client, engine):
    state = start(client)
    path = f"/api/assessments/{state['id']}"
    assert state["question"]["id"] == "concern"
    assert client.get(f"{path}/result").status_code == 409
    focus = answer(client, state, "eye").json()
    assert focus["question"]["id"] == "eye-focus"
    followup = answer(client, focus, "vision").json()
    assert followup["question"]["id"] == "eye-vision"

    back = client.get(f"{path}/next-question", params={"question_id": "eye-focus"}).json()
    assert back["selected"] == "vision"
    assert answer(client, back, "vision").json() == followup
    changed = answer(client, back, "comfort").json()
    assert changed["question"]["id"] == "eye-comfort"
    assert [row["value"] for row in changed["answers"]] == ["eye", "comfort"]
    assert answer(client, followup, "glasses").status_code == 409

    response = answer(client, changed, "screens")
    assert response.status_code == 200, response.text
    completed = response.json()
    assert completed["result"]["category"]["id"] == "eye"
    assert completed["result"]["rule"]["id"] == "eye-topic"
    assert [item["value"] for item in completed["result"]["relevantAnswers"]] == ["comfort", "screens"]
    assert client.get(f"{path}/next-question").status_code == 409
    assert answer(client, changed, "outdoors").status_code == 409

    engine.dispose()
    with TestClient(create_app(engine), base_url="http://localhost", client=("127.0.0.1", 5051), headers=HEADERS) as fresh:
        assert fresh.get(f"{path}/result").json() == completed
        history = fresh.get(HISTORY)
        assert completed in history.json()
        assert history.headers["Cache-Control"] == "no-store"
    with Session(engine) as db:
        assert db.get(m.AssessmentSession, UUID(state["id"])).patient_id == "demo-alex"
        answers = db.scalars(select(m.AssessmentAnswer).where(
            m.AssessmentAnswer.session_id == UUID(state["id"]),
        ).order_by(m.AssessmentAnswer.position)).all()
        assert [(row.question_id, row.option_value) for row in answers] == [
            ("concern", "eye"), ("eye-focus", "comfort"), ("eye-comfort", "screens"),
        ]


def test_server_validates_drafts_and_out_of_path_answers(client):
    state = start(client)
    path = f"/api/assessments/{state['id']}"
    assert answer(client, state, "glasses").status_code == 422
    assert answer(client, state, "check", "eye-vision").status_code == 409
    assert client.get(f"{path}/next-question", params={"question_id": "eye-vision"}).status_code == 409
    assert client.post(f"{path}/answers", json={"questionId": "concern", "optionValue": "eye", "revision": True}).status_code == 422
    focus = answer(client, state, "skin").json()
    assert client.get(f"{path}/next-question").json() == focus
    assert state["id"] not in {row["id"] for row in client.get(HISTORY).json()}
    assert client.get(f"/api/assessments/{uuid4()}/result").status_code == 404


def test_database_rules_control_branch_fallback_and_cycle(client, engine):
    with Session(engine) as db, db.begin():
        db.get(m.QuestionTransition, ("eye-focus", "vision")).next_question_id = "concern"
        db.delete(db.get(m.QuestionTransition, ("concern", "unsure")))
    eye = answer(client, start(client), "eye").json()
    loop = answer(client, eye, "vision")
    assert loop.status_code == 409
    assert client.get(f"/api/assessments/{eye['id']}/next-question").json() == eye
    unsure = answer(client, start(client), "unsure").json()
    assert unsure["result"]["rule"]["id"] == "general-fallback"
    assert unsure["result"]["category"]["id"] == "general"


def test_concurrent_writes_cannot_both_apply_same_revision(client):
    state = start(client)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(answer, client, state, option) for option in ("eye", "skin")]
        assert sorted(future.result().status_code for future in futures) == [200, 409]
    latest = client.get(f"/api/assessments/{state['id']}/next-question").json()
    assert latest["revision"] == 1
    assert len(latest["answers"]) == 1


def test_relational_filters_and_future_slots(client, engine):
    directory = client.get("/api/doctors").json()
    assert len(directory["doctors"]) == 12
    assert len(directory["specialties"]) == 3
    assert len({row["district"] for row in directory["facilities"]}) == 3
    query = {"category_id": "eye", "district": "Dhaka", "specialty_id": "ophthalmology", "search": "CLEARFIELD"}
    assert {row["id"] for row in client.get("/api/doctors", params=query).json()["doctors"]} == {"maya", "farah"}
    assert client.get("/api/doctors", params={"category_id": "eye", "specialty_id": "dermatology"}).json()["doctors"] == []
    assert client.get("/api/doctors", params={"search": "%"}).json()["doctors"] == []
    assert client.get("/api/doctors", params={"within_days": 90}).status_code == 422
    assert client.get("/api/doctors/missing/slots").status_code == 404
    slots = client.get("/api/doctors/maya/slots").json()
    assert len(slots) == 3
    assert all(row["status"] == "available" and datetime.fromisoformat(row["startsAt"]) > datetime.now(UTC) for row in slots)
    assert len(client.get("/api/doctors/maya/slots", params={"within_days": 7}).json()) < len(slots)

    with Session(engine) as db, db.begin():
        db.get(m.CategorySpecialty, ("eye", "ophthalmology")).position = 1
        db.flush()
        db.add(m.CategorySpecialty(category_id="eye", specialty_id="dermatology", position=0))
    assert client.get("/api/doctors", params={"category_id": "eye", "specialty_id": "dermatology"}).json()["doctors"]


def test_history_is_local_and_only_for_seeded_demo_patient(client, engine):
    assert client.get("/api/patients/another-patient/history").status_code == 404
    assert client.post("/api/assessments", json={"patientId": "another-patient"}).status_code == 404
    assert client.get(HISTORY, headers={"X-Aurore-Demo": ""}).status_code == 403
    assert client.get(HISTORY, headers={"Origin": "https://example.org"}).status_code == 403
    assert client.get(HISTORY, headers={"Host": "example.org"}).status_code == 400
    with TestClient(create_app(engine), base_url="http://localhost", client=("192.0.2.10", 4321), headers=HEADERS) as remote:
        assert remote.get(HISTORY).status_code == 403


def test_reset_removes_only_added_demo_assessments_and_answers(client, engine):
    baseline = client.get(HISTORY).json()
    state = start(client)
    partial = answer(client, state, "eye").json()
    second = answer(client, start(client), "skin").json()
    completed = answer(client, second, "unsure").json()
    other_id = uuid4()
    with Session(engine) as db, db.begin():
        db.add(m.Patient(id="other-demo", name="Another synthetic patient"))
        db.flush()
        db.add(m.AssessmentSession(
            id=other_id, patient_id="other-demo", questionnaire_id="aurore-v01",
            started_at=datetime.now(UTC), revision=0, current_question_id="concern",
        ))

    reset = "/api/patients/demo-alex/reset-demo"
    assert client.post(reset, headers={"X-Aurore-Demo": ""}).status_code == 403
    assert client.post("/api/patients/other-demo/reset-demo").status_code == 404
    response = client.post(reset)
    assert response.status_code == 200
    assert response.json() == baseline
    assert client.post(reset).json() == baseline
    assert client.get(HISTORY).json() == baseline
    assert client.get(f"/api/assessments/{completed['id']}/result").status_code == 404
    assert client.get(f"/api/assessments/{partial['id']}/next-question").status_code == 404
    with Session(engine) as db:
        assert db.get(m.AssessmentSession, other_id) is not None
        assert db.get(m.AssessmentAnswer, (UUID(completed["id"]), 0)) is None
        assert db.get(m.AssessmentAnswer, (UUID(partial["id"]), 0)) is None
        assert db.scalar(select(func.count()).select_from(m.AvailableSlot)) == 60


def test_seed_is_repeatable_and_postgres_enforces_constraints(engine):
    with Session(engine) as db, db.begin():
        seed(db, datetime.now(UTC).date())
        assert db.scalar(select(func.count()).select_from(m.AssessmentSession)) == 2
        assert db.scalar(select(func.count()).select_from(m.AvailableSlot)) == 60
    for invalid in (
        m.AssessmentAnswer(session_id=UUID("00000000-0000-4000-8000-000000000001"), position=10,
                           question_id="eye-vision", option_value="wellness"),
        m.AvailableSlot(id="invalid", doctor_id="maya", starts_at=datetime.now(UTC) + timedelta(days=30), status="booked"),
        m.QuestionTransition(question_id="general-checkup", option_value="wellness"),
    ):
        with pytest.raises(IntegrityError), Session(engine) as db, db.begin():
            db.add(invalid)
