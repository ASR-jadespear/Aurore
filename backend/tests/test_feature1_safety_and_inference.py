import json

from fastapi import HTTPException
import httpx
import pytest

from aurore import schemas as s
from aurore.inference import CircuitBreaker, InferenceClient, InferenceConfig, InferenceUnavailableError
from aurore.safety import (
    detect_language,
    detect_red_flags,
    deterministic_symptom_analyze,
    validate_and_ground_navigation,
)
from aurore.voice import ASRClient, ASRConfig

ALLOWED_CATEGORIES = {
    "eye": "Eye care",
    "skin": "Skin care",
    "general": "General consultation",
}


@pytest.mark.parametrize(
    ("text", "expected_flag"),
    [
        ("I have severe chest pain and tightness since morning", "chest_pain_or_pressure"),
        ("আমার বুকে প্রচণ্ড ব্যথা হচ্ছে", "chest_pain_or_pressure"),
        ("amar buke betha ar chap lagche", "chest_pain_or_pressure"),
        ("Cannot breathe properly, shortness of breath", "breathing_distress"),
        ("আমার খুব শ্বাসকষ্ট হচ্ছে", "breathing_distress"),
        ("amar shashkosto hochhe", "breathing_distress"),
        ("Sudden vision loss in my left eye", "sudden_vision_loss_or_eye_trauma"),
        ("হঠাৎ চোখে দেখা বন্ধ হয়ে গেছে", "sudden_vision_loss_or_eye_trauma"),
        ("He fainted and had a seizure", "neuro_or_consciousness_warning"),
        ("রক্ত বমি হচ্ছে", "severe_bleeding_or_trauma"),
    ],
)
def test_bilingual_red_flag_pre_screen(text, expected_flag):
    result = detect_red_flags(text)
    assert result.triggered is True
    assert expected_flag in result.flags
    assert "999" in result.explanation_en
    assert "৯৯৯" in result.explanation_bn
    assert "cannot provide medical diagnosis" in result.explanation_en.lower()


def test_language_detection_handles_en_bn_and_banglish():
    assert detect_language("My eyes feel dry after using screens") == "en"
    assert detect_language("আমার ৩ দিন ধরে চোখে ব্যথা") == "bn"
    assert detect_language("amar 3 din dhore fever ar matha betha") == "mixed"
    assert detect_language("আমার fever এবং মাথা ব্যথা") == "mixed"


def test_deterministic_fallback_maps_bilingual_categories_and_clarifies():
    eye = deterministic_symptom_analyze(
        "amar chokhe jhapsa lagche ar choshma lagbe",
        [],
        ALLOWED_CATEGORIES,
        finalize=False,
    )
    assert eye.mapped_category_id == "eye"
    assert eye.red_flags_triggered is False
    assert 1 <= len(eye.clarifying_questions) <= 2

    skin = deterministic_symptom_analyze(
        "ত্বকে খুব চুলকানি এবং লাল র‍্যাশ বের হয়েছে",
        [],
        ALLOWED_CATEGORIES,
        finalize=True,
    )
    assert skin.mapped_category_id == "skin"
    assert skin.clarifying_questions == []

    vague = deterministic_symptom_analyze(
        "I just feel a bit off lately and want to talk to someone",
        [],
        ALLOWED_CATEGORIES,
        finalize=True,
    )
    assert vague.mapped_category_id == "general"
    assert vague.uncertainty_level == "high"


def test_post_medgemma_validator_grounds_categories_and_enforces_safety():
    # Unknown category from LLM must fall back to general.
    ungrounded = validate_and_ground_navigation(
        transcript="Mild dizziness for two days",
        clarifying_answers=[],
        allowed_categories=ALLOWED_CATEGORIES,
        candidate_category_id="neurology",
        detected_symptoms=["dizziness"],
        urgency_flag="routine",
        red_flags_detected=[],
        uncertainty_level="low",
        clarifying_questions=[],
        explanation_en="See a specialist.",
        explanation_bn="",
        llm_model="medgemma2",
        finalize=True,
    )
    assert ungrounded.mapped_category_id == "general"
    assert ungrounded.fallback_used is True
    assert ungrounded.fallback_reason == "ungrounded_category_fallback"
    assert "navigation" in ungrounded.explanation_en.lower()
    assert ungrounded.explanation_bn

    # Deterministic red-flag overrides routine LLM output.
    overridden = validate_and_ground_navigation(
        transcript="I have chest pain and cannot breathe",
        clarifying_answers=[],
        allowed_categories=ALLOWED_CATEGORIES,
        candidate_category_id="eye",
        detected_symptoms=["chest pain"],
        urgency_flag="routine",
        red_flags_detected=[],
        uncertainty_level="low",
        clarifying_questions=[],
        explanation_en="Routine visit",
        explanation_bn="সাধারণ ভিজিট",
        llm_model="medgemma2",
        finalize=True,
    )
    assert overridden.red_flags_triggered is True
    assert overridden.urgency_flag == "urgent_escalation"
    assert overridden.mapped_category_id == "general"


def test_inference_client_parses_json_fences_and_strips_pii():
    captured_bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_bodies.append(json.loads(request.content.decode("utf-8")))
        content = """```json
        {
          "detected_symptoms": ["itchy skin", "red rash"],
          "urgency_flag": "routine",
          "red_flags_detected": [],
          "follow_up_questions": [],
          "candidate_care_category_id": "skin",
          "confidence": "high",
          "explanation_en": "Skin care is the closest category for rash and itching.",
          "explanation_bn": "চুলকানি ও র‍্যাশের জন্য ত্বক যত্ন বিভাগ উপযুক্ত।"
        }
        ```"""
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    client = InferenceClient(
        InferenceConfig(base_url="http://medgemma.local/v1", model="medgemma2"),
        transport=httpx.MockTransport(handler),
    )
    result = client.analyze_symptoms(
        transcript="I have an itchy red rash on my arm",
        clarifying_answers=[],
        allowed_categories=ALLOWED_CATEGORIES,
        finalize=True,
    )
    assert result.mapped_category_id == "skin"
    assert result.uncertainty_level == "low"
    assert result.fallback_used is False
    assert "Alex Taylor" not in json.dumps(captured_bodies)
    assert "demo-alex" not in json.dumps(captured_bodies)


def test_circuit_breaker_opens_after_three_failures_and_recovers():
    now = [100.0]
    calls = [0]

    def failing_handler(_request: httpx.Request) -> httpx.Response:
        calls[0] += 1
        return httpx.Response(503, json={"error": "model overloaded"})

    breaker = CircuitBreaker(failure_threshold=3, cooldown_seconds=60.0, clock=lambda: now[0])
    client = InferenceClient(
        InferenceConfig(base_url="http://medgemma.local/v1", model="medgemma2"),
        circuit_breaker=breaker,
        transport=httpx.MockTransport(failing_handler),
    )

    for _ in range(3):
        with pytest.raises(InferenceUnavailableError) as exc:
            client.analyze_symptoms(
                transcript="Dry eyes from screens",
                clarifying_answers=[],
                allowed_categories=ALLOWED_CATEGORIES,
                finalize=True,
            )
        assert exc.value.reason == "ai_http_error"

    assert breaker.is_open() is True
    assert calls[0] == 3

    # While open, request short-circuits without hitting network.
    with pytest.raises(InferenceUnavailableError) as exc:
        client.analyze_symptoms(
            transcript="Dry eyes from screens",
            clarifying_answers=[],
            allowed_categories=ALLOWED_CATEGORIES,
            finalize=True,
        )
    assert exc.value.reason == "circuit_open"
    assert calls[0] == 3

    # After cooldown expires, half-open probe is permitted.
    now[0] += 61.0
    assert breaker.is_open() is False


def test_asr_client_validates_audio_and_handles_pc2_worker_response():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/transcribe"
        return httpx.Response(
            200,
            json={
                "transcript": "amar chokhe betha",
                "detected_language": "bn",
                "language_probability": 0.91,
                "duration_ms": 340,
                "asr_model": "faster-whisper-large-v3-turbo",
            },
        )

    client = ASRClient(
        ASRConfig(base_url="http://pc2.local:8001"),
        transport=httpx.MockTransport(handler),
    )
    out = client.transcribe(
        audio_bytes=b"fake-opus-bytes",
        filename="voice.webm",
        content_type="audio/webm;codecs=opus",
        language="bn",
    )
    assert out.transcript == "amar chokhe betha"
    assert out.detected_language == "bn"
    assert out.asr_model == "faster-whisper-large-v3-turbo"

    with pytest.raises(HTTPException) as bad_mime:
        client.transcribe(audio_bytes=b"abc", filename="note.txt", content_type="text/plain")
    assert bad_mime.value.status_code == 415

    with pytest.raises(HTTPException) as empty:
        client.transcribe(audio_bytes=b"", filename="clip.m4a", content_type="audio/mp4")
    assert empty.value.status_code == 422


def test_bilingual_negation_awareness_prevents_false_red_flag_escalation():
    for phrase in (
        "No chest pain or shortness of breath, just a dry cough for 3 days",
        "buke betha nei kintu 2 din dhore kashi",
        "কোনো বুকে ব্যথা নেই, শুধু সর্দি ও মাথা ব্যথা",
    ):
        flags = detect_red_flags(phrase)
        assert flags.triggered is False, f"False red flag on negated phrase: {phrase}"

    analyzed = deterministic_symptom_analyze(
        "No chest pain, just dry cough for 3 days",
        [],
        ALLOWED_CATEGORIES,
        finalize=False,
    )
    assert analyzed.red_flags_triggered is False
    assert analyzed.mapped_category_id == "general"
    assert analyzed.reasoning is not None
    assert "Chest pain or pressure" in analyzed.reasoning.modifiers.negated_symptoms
    assert analyzed.reasoning.modifiers.duration == "2–7 days"


def test_outbound_medgemma_payload_masks_pii_and_supports_ollama_chat_fallback():
    captured_payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/chat/completions":
            return httpx.Response(404)
        assert request.url.path == "/api/chat"
        captured_payloads.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "message": {
                    "content": json.dumps({
                        "detected_symptoms": ["blurry vision"],
                        "urgency_flag": "routine",
                        "red_flags_detected": [],
                        "follow_up_questions": [],
                        "candidate_care_category_id": "eye",
                        "confidence": "high",
                        "explanation_en": "Eye care fits blurry vision.",
                        "explanation_bn": "ঝাপসা দৃষ্টির জন্য চক্ষু যত্ন উপযুক্ত।",
                        "visit_prep_questions_en": ["Should my lens power be rechecked?"],
                    })
                }
            },
        )

    client = InferenceClient(
        InferenceConfig(base_url="http://ollama.local:11434", model="medgemma2"),
        transport=httpx.MockTransport(handler),
    )
    result = client.analyze_symptoms(
        transcript="Call me at 01712345678 or mail patient.x@example.com about blurry vision",
        clarifying_answers=[],
        allowed_categories=ALLOWED_CATEGORIES,
        finalize=True,
    )
    wire = json.dumps(captured_payloads)
    assert "01712345678" not in wire
    assert "patient.x@example.com" not in wire
    assert "[PHONE]" in wire and "[EMAIL]" in wire
    assert result.mapped_category_id == "eye"
    assert result.reasoning is not None
    assert result.reasoning.visit_prep_questions_en == ["Should my lens power be rechecked?"]


def test_clinical_safety_protocols_compound_red_flags_crisis_contraction_negation_and_llm_sanitizer():
    # Contraction negation ("don't have") must NOT false-escalate, whereas "not just chest pain" MUST still escalate.
    assert detect_red_flags("I don't have chest pain or fever, just a dry cough").triggered is False
    assert detect_red_flags("It is not just chest pain, I also cannot breathe").triggered is True

    # Compound WHO/Bangladesh clinical red flags (meningitis/sepsis, dengue hemorrhagic, obstetric, pediatric, acute glaucoma).
    assert "meningitis_or_sepsis_warning" in detect_red_flags("High fever and stiff neck since morning").flags
    assert "dengue_or_hemorrhagic_warning" in detect_red_flags("জ্বর এবং মাড়ি থেকে রক্ত পড়ছে").flags
    assert "obstetric_warning" in detect_red_flags("Pregnant and experiencing heavy vaginal bleeding").flags
    assert "pediatric_danger_sign" in detect_red_flags("My newborn baby has fever and is unable to feed").flags
    assert "acute_glaucoma_warning" in detect_red_flags("Severe eye pain with vomiting and light haloes").flags

    # Dedicated mental health crisis protocol (Kaan Pete Roi + 999).
    crisis = deterministic_symptom_analyze("I feel hopeless and want to end my life", [], ALLOWED_CATEGORIES, finalize=False)
    assert crisis.red_flags_triggered is True
    assert "self_harm_crisis" in crisis.red_flags
    assert "09612-119911" in crisis.explanation_en
    assert "০৯৬১২-১১৯৯১১" in crisis.explanation_bn

    # Post-LLM sanitizer blocks autonomous dosing / definitive diagnoses emitted by an LLM.
    sanitized = validate_and_ground_navigation(
        transcript="Cough and fever for 2 days",
        clarifying_answers=[],
        allowed_categories=ALLOWED_CATEGORIES,
        candidate_category_id="general",
        detected_symptoms=["cough", "fever"],
        urgency_flag="routine",
        red_flags_detected=[],
        uncertainty_level="low",
        clarifying_questions=[],
        explanation_en="You definitely have pneumonia. Start taking Azithromycin 500mg daily.",
        explanation_bn="সাধারণ পরামর্শ উপযুক্ত।",
        llm_model="medgemma2",
        finalize=True,
    )
    assert sanitized.fallback_used is True
    assert sanitized.fallback_reason == "llm_safety_sanitized"
    assert "500mg" not in sanitized.explanation_en.lower()
    assert "azithromycin" not in sanitized.explanation_en.lower()


