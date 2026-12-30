from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import json
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aurore import models as m
from aurore.inference import InferenceClient, InferenceConfig
from aurore.main import create_app
from aurore.voice import ASRClient, ASRConfig

HEADERS = {"X-Aurore-Demo": "local"}


def _make_client(engine, *, inference_client=None, asr_client=None):
    app = create_app(engine, inference_client=inference_client, asr_client=asr_client)
    return TestClient(app, base_url="http://localhost", client=("127.0.0.1", 5052), headers=HEADERS)


def test_healthz_and_ai_status_endpoint(engine):
    unconfigured = InferenceClient(InferenceConfig(base_url=None, model="medgemma2"))
    asr_off = ASRClient(ASRConfig(base_url=None))
    with _make_client(engine, inference_client=unconfigured, asr_client=asr_off) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        ready = client.get("/readyz")
        assert ready.status_code == 200
        assert ready.json() == {"status": "ok", "database": "reachable"}
        assert ready.headers.get("X-Request-ID")
        assert client.get("/api/ai/status", headers={"X-Aurore-Demo": ""}).status_code == 403
        status = client.get("/api/ai/status")
        assert status.status_code == 200
        assert status.json() == {
            "medgemmaConfigured": False,
            "medgemmaModel": None,
            "medgemmaCircuitOpen": False,
            "asrConfigured": False,
            "asrCircuitOpen": False,
            "deterministicFallbackReady": True,
        }


def test_voice_transcribe_proxy_and_unconfigured_fallback(engine):
    asr_off = ASRClient(ASRConfig(base_url=None))
    with _make_client(engine, asr_client=asr_off) as client:
        res = client.post(
            "/api/voice/transcribe",
            files={"file": ("clip.webm", b"fake-audio-data", "audio/webm;codecs=opus")},
        )
        assert res.status_code == 503

    def asr_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/transcribe"
        return httpx.Response(
            200,
            json={
                "transcript": "আমার চোখে ঝাপসা লাগছে",
                "detected_language": "bn",
                "language_probability": 0.95,
                "duration_ms": 210,
                "asr_model": "faster-whisper-large-v3-turbo",
            },
        )

    asr_on = ASRClient(ASRConfig(base_url="http://pc2.local:8001"), transport=httpx.MockTransport(asr_handler))
    with _make_client(engine, asr_client=asr_on) as client:
        res = client.post(
            "/api/voice/transcribe",
            files={"file": ("ios_clip.m4a", b"fake-m4a-bytes", "audio/mp4")},
            data={"language": "bn"},
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["transcript"] == "আমার চোখে ঝাপসা লাগছে"
        assert body["detectedLanguage"] == "bn"
        assert body["asrModel"] == "faster-whisper-large-v3-turbo"


def test_red_flag_pre_screen_short_circuits_medgemma_and_persists_trace(engine):
    llm_called = [0]

    def should_not_be_called(_request: httpx.Request) -> httpx.Response:
        llm_called[0] += 1
        return httpx.Response(500)

    inference = InferenceClient(
        InferenceConfig(base_url="http://medgemma.local/v1", model="medgemma2"),
        transport=httpx.MockTransport(should_not_be_called),
    )
    with _make_client(engine, inference_client=inference) as client:
        response = client.post(
            "/api/intake/analyze",
            json={
                "patientId": "demo-alex",
                "transcript": "আমার বুকে ব্যথা এবং শ্বাসকষ্ট হচ্ছে",
                "inputChannel": "voice_verified",
                "asrModel": "faster-whisper-large-v3-turbo",
                "finalize": False,
            },
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert llm_called[0] == 0
        assert payload["status"] == "completed"
        assessment = payload["assessment"]
        assert assessment["intakeMode"] == "safety_escalation"
        assert assessment["inputChannel"] == "voice_verified"
        assert assessment["result"]["rule"]["id"] == "safety-urgent-escalation"
        trace = assessment["intakeTrace"]
        assert trace["redFlagsTriggered"] is True
        assert trace["urgencyFlag"] == "urgent_escalation"
        assert "chest_pain_or_pressure" in trace["redFlags"]
        assert "breathing_distress" in trace["redFlags"]

        # Persisted in history and PostgreSQL ai_intake_traces.
        history = client.get("/api/patients/demo-alex/history").json()
        assert any(item["id"] == assessment["id"] for item in history)

    with Session(engine) as db:
        row = db.scalar(select(m.AiIntakeTrace).where(m.AiIntakeTrace.session_id == UUID(assessment["id"])))
        assert row is not None
        assert row.red_flags_triggered is True
        assert row.mapped_category_id == "general"


def test_medgemma_two_step_clarifying_flow_and_ungrounded_category_fallback(engine):
    responses = iter([
        {
            "detected_symptoms": ["blurry vision", "eye discomfort"],
            "urgency_flag": "routine",
            "red_flags_detected": [],
            "follow_up_questions": [
                {
                    "id": "eye-screen-time",
                    "prompt_en": "Does this happen mostly during screen use?",
                    "prompt_bn": "এটি কি মূলত স্ক্রিন ব্যবহারের সময় হয়?",
                    "options": [
                        {"value": "yes", "label_en": "Yes, mostly on screens", "label_bn": "হ্যাঁ, মূলত স্ক্রিনে"},
                        {"value": "no", "label_en": "No, all day", "label_bn": "না, সারাদিন"},
                    ],
                }
            ],
            "candidate_care_category_id": "eye",
            "confidence": "medium",
            "explanation_en": "Eye care looks most relevant for blurred vision.",
            "explanation_bn": "ঝাপসা দৃষ্টির জন্য চক্ষু যত্ন সবচেয়ে প্রাসঙ্গিক।",
        },
        {
            "detected_symptoms": ["blurry vision", "screen eye strain"],
            "urgency_flag": "routine",
            "red_flags_detected": [],
            "follow_up_questions": [],
            "candidate_care_category_id": "eye",
            "confidence": "high",
            "explanation_en": "Eye care (Ophthalmology) matches your verified eye comfort details.",
            "explanation_bn": "আপনার যাচাইকৃত বর্ণনা অনুযায়ী চক্ষু যত্ন বিভাগ উপযুক্ত।",
        },
        {
            "detected_symptoms": ["general dizziness"],
            "urgency_flag": "routine",
            "red_flags_detected": [],
            "follow_up_questions": [],
            "candidate_care_category_id": "hallucinated-neurology",
            "confidence": "high",
            "explanation_en": "See a neurologist.",
            "explanation_bn": "",
        },
    ])

    def medgemma_handler(_request: httpx.Request) -> httpx.Response:
        content = json.dumps(next(responses))
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    inference = InferenceClient(
        InferenceConfig(base_url="http://medgemma.local/v1", model="medgemma-2-e4b"),
        transport=httpx.MockTransport(medgemma_handler),
    )

    with _make_client(engine, inference_client=inference) as client:
        baseline_count = len(client.get("/api/patients/demo-alex/history").json())

        # Step 1: returns clarifying question, does NOT pollute completed history.
        step1 = client.post(
            "/api/intake/analyze",
            json={
                "patientId": "demo-alex",
                "transcript": "My eyes feel blurry after work",
                "inputChannel": "text",
                "finalize": False,
            },
        )
        assert step1.status_code == 200, step1.text
        s1 = step1.json()
        assert s1["status"] == "needs-clarification"
        assert len(s1["clarifyingQuestions"]) == 1
        assert s1["preliminaryCategory"]["id"] == "eye"
        assert len(client.get("/api/patients/demo-alex/history").json()) == baseline_count

        # Step 2: submit clarifying answer -> persists completed assessment & trace.
        step2 = client.post(
            "/api/intake/analyze",
            json={
                "patientId": "demo-alex",
                "transcript": "My eyes feel blurry after work",
                "inputChannel": "text",
                "clarifyingAnswers": [
                    {
                        "questionId": "eye-screen-time",
                        "questionLabel": "Does this happen mostly during screen use?",
                        "answerValue": "yes",
                        "answerLabel": "Yes, mostly on screens",
                    }
                ],
                "finalize": True,
            },
        )
        assert step2.status_code == 200, step2.text
        s2 = step2.json()
        assert s2["status"] == "completed"
        assessment = s2["assessment"]
        assert assessment["intakeMode"] == "medgemma_assisted"
        assert assessment["result"]["category"]["id"] == "eye"
        assert assessment["result"]["rule"]["id"] == "ai-eye-navigation"
        assert assessment["intakeTrace"]["llmModel"] == "medgemma-2-e4b"
        assert assessment["intakeTrace"]["fallbackUsed"] is False

        # Verify doctors fetched from PostgreSQL for mapped category (zero hardcoded doctor names).
        doctors = client.get("/api/doctors", params={"category_id": assessment["result"]["category"]["id"]}).json()
        assert len(doctors["doctors"]) >= 2
        assert doctors["permittedSpecialtyIds"] == ["ophthalmology"]

        # Step 3: ungrounded category from MedGemma falls back safely to general.
        ungrounded = client.post(
            "/api/intake/analyze",
            json={
                "patientId": "demo-alex",
                "transcript": "Mild dizziness today",
                "inputChannel": "text",
                "finalize": True,
            },
        ).json()
        assert ungrounded["status"] == "completed"
        assert ungrounded["assessment"]["result"]["category"]["id"] == "general"
        assert ungrounded["assessment"]["intakeTrace"]["fallbackUsed"] is True
        assert ungrounded["assessment"]["intakeTrace"]["fallbackReason"] == "ungrounded_category_fallback"


def test_medgemma_outage_falls_back_cleanly_to_deterministic_engine(engine):
    def down_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "service unavailable"})

    inference = InferenceClient(
        InferenceConfig(base_url="http://medgemma.local/v1", model="medgemma2"),
        transport=httpx.MockTransport(down_handler),
    )
    with _make_client(engine, inference_client=inference) as client:
        res = client.post(
            "/api/intake/analyze",
            json={
                "patientId": "demo-alex",
                "transcript": "I have dry itchy skin and a mild rash on my hands",
                "inputChannel": "text",
                "finalize": True,
            },
        )
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["status"] == "completed"
        assert data["assessment"]["intakeMode"] == "deterministic_rule"
        assert data["assessment"]["result"]["category"]["id"] == "skin"
        assert data["assessment"]["intakeTrace"]["fallbackUsed"] is True
        assert data["assessment"]["intakeTrace"]["fallbackReason"] == "ai_http_error"


def test_atomic_appointment_booking_concurrency_cancel_and_reset(engine):
    with _make_client(engine) as client:
        maya_slots = client.get("/api/doctors/maya/slots").json()
        assert len(maya_slots) == 3
        target_slot = maya_slots[0]

        # Concurrent double-booking race test: exactly 1 succeeds (201) and 1 fails (409).
        def book_once():
            return client.post(
                "/api/appointments",
                json={
                    "patientId": "demo-alex",
                    "doctorId": "maya",
                    "slotId": target_slot["id"],
                    "notes": "Synthetic eye check",
                },
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(book_once) for _ in range(2)]
            results = [future.result() for future in futures]

        assert sorted(r.status_code for r in results) == [201, 409]
        booked = next(r.json() for r in results if r.status_code == 201)
        assert booked["status"] == "confirmed"
        assert booked["doctor"]["id"] == "maya"
        assert booked["slot"]["id"] == target_slot["id"]

        # Booked slot is excluded from both single-doctor and batched directory slot queries.
        remaining_slots = client.get("/api/doctors/maya/slots").json()
        assert len(remaining_slots) == 2
        assert target_slot["id"] not in {slot["id"] for slot in remaining_slots}
        batched_directory = client.get("/api/doctors", params={"category_id": "eye"}).json()
        assert target_slot["id"] not in {slot["id"] for slot in batched_directory["slots"]}
        assert any(slot["doctorId"] == "maya" for slot in batched_directory["slots"])

        # Validation checks: wrong doctor (422), unavailable/past slots (409), missing slot (404).
        assert client.post(
            "/api/appointments",
            json={"patientId": "demo-alex", "doctorId": "mina", "slotId": remaining_slots[0]["id"]},
        ).status_code == 422
        assert client.post(
            "/api/appointments",
            json={"patientId": "demo-alex", "doctorId": "maya", "slotId": "maya-unavailable"},
        ).status_code == 409
        assert client.post(
            "/api/appointments",
            json={"patientId": "demo-alex", "doctorId": "maya", "slotId": "maya-past"},
        ).status_code == 409
        assert client.post(
            "/api/appointments",
            json={"patientId": "demo-alex", "doctorId": "maya", "slotId": "missing-slot"},
        ).status_code == 404

        # Listing appointments returns the confirmed booking.
        listed = client.get("/api/patients/demo-alex/appointments").json()
        assert len(listed) == 1
        assert listed[0]["id"] == booked["id"]

        # Cancelling frees the slot immediately and allows re-booking (partial unique index).
        cancelled = client.post(f"/api/appointments/{booked['id']}/cancel")
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"
        assert cancelled.json()["cancelledAt"] is not None
        assert client.post(f"/api/appointments/{booked['id']}/cancel").status_code == 409

        restored_slots = client.get("/api/doctors/maya/slots").json()
        assert len(restored_slots) == 3
        assert target_slot["id"] in {slot["id"] for slot in restored_slots}

        rebooked = book_once()
        assert rebooked.status_code == 201

        # Reset demo clears appointments and ai_intake_traces while preserving seeded sessions & slots.
        reset = client.post("/api/patients/demo-alex/reset-demo")
        assert reset.status_code == 200
        assert len(reset.json()) == 2
        assert client.get("/api/patients/demo-alex/appointments").json() == []
        assert len(client.get("/api/doctors/maya/slots").json()) == 3

    # Verify PostgreSQL partial unique index & CHECK constraints directly.
    now = datetime.now(UTC)
    with Session(engine) as db, db.begin():
        db.add(m.Appointment(
            id=uuid4(), patient_id="demo-alex", doctor_id="maya",
            slot_id=target_slot["id"], status="confirmed", booked_at=now, cancelled_at=None,
        ))
    for invalid in (
        m.Appointment(
            id=uuid4(), patient_id="demo-alex", doctor_id="maya",
            slot_id=target_slot["id"], status="confirmed", booked_at=now, cancelled_at=None,
        ),
        m.Appointment(
            id=uuid4(), patient_id="demo-alex", doctor_id="maya",
            slot_id="maya-late", status="confirmed", booked_at=now, cancelled_at=now,
        ),
        m.Appointment(
            id=uuid4(), patient_id="demo-alex", doctor_id="maya",
            slot_id="maya-late", status="cancelled", booked_at=now, cancelled_at=now - timedelta(minutes=5),
        ),
    ):
        with pytest.raises(IntegrityError), Session(engine) as db, db.begin():
            db.add(invalid)

    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(m.Appointment)) == 1


def test_pg_trgm_symptom_lexicon_and_edge_proxy_opt_in(engine, monkeypatch):
    # Misspelled Banglish ("buke bethaa" ~ "buke betha", "chokhe jhapsaa" ~ "chokhe jhapsa")
    # should match via PostgreSQL pg_trgm word_similarity, while "matha betha" must NOT false-escalate.
    unconfigured = InferenceClient(InferenceConfig(base_url=None, model="medgemma2"))
    with _make_client(engine, inference_client=unconfigured) as client:
        red_flag_typo = client.post(
            "/api/intake/analyze",
            json={
                "patientId": "demo-alex",
                "transcript": "amar buke bethaa lagche",
                "inputChannel": "text",
                "finalize": True,
            },
        )
        assert red_flag_typo.status_code == 200, red_flag_typo.text
        rf_data = red_flag_typo.json()
        assert rf_data["status"] == "completed"
        assert rf_data["assessment"]["intakeMode"] == "safety_escalation"
        assert "chest_pain_or_pressure" in rf_data["assessment"]["intakeTrace"]["redFlags"]

        benign_headache = client.post(
            "/api/intake/analyze",
            json={
                "patientId": "demo-alex",
                "transcript": "amar matha betha lagche",
                "inputChannel": "text",
                "finalize": True,
            },
        )
        assert benign_headache.status_code == 200, benign_headache.text
        headache_data = benign_headache.json()
        assert headache_data["assessment"]["intakeMode"] == "deterministic_rule"
        assert headache_data["assessment"]["intakeTrace"]["redFlagsTriggered"] is False
        assert headache_data["assessment"]["result"]["category"]["id"] == "general"

        eye_typo = client.post(
            "/api/intake/analyze",
            json={
                "patientId": "demo-alex",
                "transcript": "amar chokhe jhapsaa lagche",
                "inputChannel": "text",
                "finalize": True,
            },
        )
        assert eye_typo.status_code == 200, eye_typo.text
        eye_data = eye_typo.json()
        assert eye_data["status"] == "completed"
        assert eye_data["assessment"]["result"]["category"]["id"] == "eye"

    # Opt-in Docker edge proxy env allows internal Caddy Host & client IP when explicitly configured.
    monkeypatch.setenv("AURORE_ALLOWED_HOSTS", "api")
    monkeypatch.setenv("AURORE_TRUSTED_PROXIES", "*")
    with TestClient(
        create_app(engine),
        base_url="http://api:8000",
        client=("172.18.0.5", 4321),
        headers=HEADERS,
    ) as edge_client:
        assert edge_client.get("/api/ai/status").status_code == 200


def test_adaptive_multi_round_reasoning_and_probe_endpoint(engine):
    def medgemma_ok(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "medgemma2"}]})
        return httpx.Response(503)

    inference_probe = InferenceClient(
        InferenceConfig(base_url="http://medgemma.local/v1", model="medgemma2"),
        transport=httpx.MockTransport(medgemma_ok),
    )
    with _make_client(engine, inference_client=inference_probe) as client:
        probe = client.get("/api/ai/probe")
        assert probe.status_code == 200
        probe_body = probe.json()
        assert probe_body["medgemmaReachable"] is True
        assert probe_body["asrReachable"] is False

    # Adaptive deterministic flow: Round 1 (duration/severity) -> Round 2 (eye-warning-check) -> prompt escalation + persisted reasoning.
    with _make_client(engine) as client:
        r1 = client.post(
            "/api/intake/analyze",
            json={
                "patientId": "demo-alex",
                "transcript": "My eye feels red and uncomfortable",
                "inputChannel": "text",
                "finalize": False,
            },
        ).json()
        assert r1["status"] == "needs-clarification"
        assert r1["preliminaryCategory"]["id"] == "eye"
        assert r1["reasoning"]["clarifyingRound"] == 1

        r1_answers = [
            {
                "questionId": q["id"],
                "questionLabel": q["promptEn"],
                "answerValue": q["options"][0]["value"],
                "answerLabel": q["options"][0]["labelEn"],
            }
            for q in r1["clarifyingQuestions"]
        ]

        r2 = client.post(
            "/api/intake/analyze",
            json={
                "patientId": "demo-alex",
                "transcript": "My eye feels red and uncomfortable",
                "inputChannel": "text",
                "clarifyingAnswers": r1_answers,
                "finalize": False,
            },
        ).json()
        # Should ask targeted eye domain discriminator in round 2 if fewer than 2 answers covered domain check.
        if r2["status"] == "needs-clarification":
            assert r2["clarifyingQuestions"][0]["id"] == "eye-warning-check"
            combined_answers = r1_answers + [
                {
                    "questionId": "eye-warning-check",
                    "questionLabel": r2["clarifyingQuestions"][0]["promptEn"],
                    "answerValue": "contact-lens-pain",
                    "answerLabel": "Contact lens pain or strong light sensitivity",
                }
            ]
        else:
            combined_answers = r1_answers + [
                {
                    "questionId": "eye-warning-check",
                    "questionLabel": "Contact lens check",
                    "answerValue": "contact-lens-pain",
                    "answerLabel": "Contact lens pain or strong light sensitivity",
                }
            ]

        final = client.post(
            "/api/intake/analyze",
            json={
                "patientId": "demo-alex",
                "transcript": "My eye feels red and uncomfortable",
                "inputChannel": "text",
                "clarifyingAnswers": combined_answers,
                "finalize": True,
            },
        ).json()
        assert final["status"] == "completed"
        trace = final["assessment"]["intakeTrace"]
        assert trace["urgencyFlag"] == "prompt"
        assert trace["reasoning"]["categoryScores"][0]["categoryId"] == "eye"
        assert "Contact lens use" in trace["reasoning"]["modifiers"]["contextTags"]
        assert len(trace["reasoning"]["visitPrepQuestionsEn"]) >= 2

        with Session(engine) as db:
            row = db.scalar(select(m.AiIntakeTrace).where(m.AiIntakeTrace.session_id == UUID(final["assessment"]["id"])))
            assert row is not None
            assert row.reasoning_json.get("urgency_rationale_en")


