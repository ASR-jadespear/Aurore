from collections.abc import Callable
from dataclasses import dataclass
import json
import os
import re
import threading
import time
from typing import Literal

import httpx
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from . import schemas as s
from .safety import GroundedNavigation, UncertaintyLevel, validate_and_ground_navigation

PROMPT_VERSION = "feature1-v2"
JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.DOTALL)
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"(?:\+?880[-\s]?1\d{9}|\b01[3-9]\d{8}\b|\+?\d{1,3}[-\s]\(?\d{3}\)?[-\s]\d{3}[-\s]\d{4}\b)")
LONG_ID_RE = re.compile(r"\b\d{6,17}\b")


def redact_pii(text: str) -> str:
    """Mask email addresses, phone numbers, and numeric IDs before outbound LLM calls."""
    cleaned = EMAIL_RE.sub("[EMAIL]", text)
    cleaned = PHONE_RE.sub("[PHONE]", cleaned)
    cleaned = LONG_ID_RE.sub("[ID]", cleaned)
    return cleaned


class CircuitBreaker:
    """Thread-safe consecutive-failure circuit breaker with cooldown."""

    def __init__(
        self,
        *,
        failure_threshold: int = 3,
        cooldown_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._consecutive_failures = 0
        self._open_until = 0.0

    def is_open(self) -> bool:
        with self._lock:
            if self._consecutive_failures < self.failure_threshold:
                return False
            return self._clock() < self._open_until

    def record_success(self) -> None:
        with self._lock:
            self._consecutive_failures = 0
            self._open_until = 0.0

    def record_failure(self) -> None:
        with self._lock:
            self._consecutive_failures += 1
            if self._consecutive_failures >= self.failure_threshold:
                self._open_until = self._clock() + self.cooldown_seconds


class LLMClarifyingOption(BaseModel):
    value: str = Field(min_length=1, max_length=64)
    label_en: str = Field(min_length=1, max_length=160)
    label_bn: str = Field(default="", max_length=160)


class LLMClarifyingQuestion(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    prompt_en: str = Field(min_length=1, max_length=240)
    prompt_bn: str = Field(default="", max_length=240)
    options: list[LLMClarifyingOption] = Field(default_factory=list, max_length=5)


class MedGemmaNavigationPayload(BaseModel):
    detected_symptoms: list[str] = Field(default_factory=list, max_length=10)
    urgency_flag: Literal["routine", "prompt", "urgent_escalation"] = "routine"
    red_flags_detected: list[str] = Field(default_factory=list, max_length=10)
    follow_up_questions: list[LLMClarifyingQuestion] = Field(default_factory=list, max_length=3)
    candidate_care_category_id: str | None = None
    confidence: Literal["high", "medium", "low"] = "medium"
    explanation_en: str = ""
    explanation_bn: str = ""
    visit_prep_questions_en: list[str] = Field(default_factory=list, max_length=4)


class InferenceUnavailableError(RuntimeError):
    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class InferenceConfig:
    base_url: str | None
    model: str
    api_key: str | None = None
    timeout_seconds: float = 15.0
    prompt_version: str = PROMPT_VERSION

    @classmethod
    def from_env(cls) -> "InferenceConfig":
        raw_url = os.getenv("MEDGEMMA_BASE_URL", "").strip()
        model = os.getenv("MEDGEMMA_MODEL", "medgemma2").strip() or "medgemma2"
        api_key = os.getenv("MEDGEMMA_API_KEY", "").strip() or None
        raw_timeout = os.getenv("MEDGEMMA_TIMEOUT_SECONDS", "15").strip()
        try:
            timeout = max(1.0, min(60.0, float(raw_timeout)))
        except ValueError:
            timeout = 15.0
        return cls(
            base_url=raw_url.rstrip("/") if raw_url else None,
            model=model,
            api_key=api_key,
            timeout_seconds=timeout,
        )


def _extract_json_object(raw_text: str) -> dict:
    cleaned = raw_text.strip()
    fence = JSON_FENCE_RE.search(cleaned)
    if fence:
        cleaned = fence.group(1)
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object from inference model")
    return parsed


def _confidence_to_uncertainty(confidence: Literal["high", "medium", "low"]) -> UncertaintyLevel:
    if confidence == "high":
        return "low"
    if confidence == "low":
        return "high"
    return "medium"


def build_navigation_messages(
    *,
    transcript: str,
    clarifying_answers: list[s.IntakeClarifyingAnswer],
    allowed_categories: dict[str, str],
    finalize: bool,
) -> list[dict[str, str]]:
    categories_listing = "\n".join(f'- "{cat_id}": {label}' for cat_id, label in sorted(allowed_categories.items()))
    redacted_transcript = redact_pii(transcript)
    system_prompt = (
        "You are a non-diagnostic patient care navigation assistant for Project Aurore.\n"
        "Strict rules:\n"
        "1. NEVER provide a medical diagnosis, disease certainty, or medication prescription.\n"
        "2. NEVER invent doctor names, clinic names, or categories outside the allowed list.\n"
        "3. Understand patient symptom descriptions written in English, Bangla (বাংলা), or Banglish.\n"
        "4. Respect negations carefully (e.g. 'no chest pain', 'buke betha nei', 'বুকে ব্যথা নেই' is NOT an emergency).\n"
        "5. Choose candidate_care_category_id ONLY from the allowed care categories below, or null if unclear.\n"
        "6. If affirmative emergency warning signs are present (chest pain, breathing distress, stroke signs, "
        "fainting, severe bleeding, sudden vision loss, throat swelling, self-harm), set urgency_flag to \"urgent_escalation\".\n"
        "7. Output ONLY a valid JSON object matching this exact schema:\n"
        "{\n"
        '  "detected_symptoms": ["concise symptom phrase"],\n'
        '  "urgency_flag": "routine" | "prompt" | "urgent_escalation",\n'
        '  "red_flags_detected": [],\n'
        '  "follow_up_questions": [\n'
        '    {"id": "short-slug", "prompt_en": "...", "prompt_bn": "...", '
        '"options": [{"value": "slug", "label_en": "...", "label_bn": "..."}]}\n'
        "  ],\n"
        '  "candidate_care_category_id": "<allowed_id_or_null>",\n'
        '  "confidence": "high" | "medium" | "low",\n'
        '  "explanation_en": "Clear non-diagnostic English explanation",\n'
        '  "explanation_bn": "Clear non-diagnostic Bangla explanation",\n'
        '  "visit_prep_questions_en": ["Helpful non-diagnostic question for doctor"]\n'
        "}\n"
        f"Allowed care categories:\n{categories_listing}\n"
        + (
            "The user is finalizing now: return an empty follow_up_questions array."
            if finalize or len(clarifying_answers) >= 2
            else "You may ask 0 to 2 brief multiple-choice follow_up_questions (each with 2-4 options) if helpful."
        )
    )
    user_payload: dict[str, object] = {"verified_symptom_text": redacted_transcript}
    if clarifying_answers:
        user_payload["clarifying_answers"] = [
            {"question": redact_pii(item.question_label), "answer": redact_pii(item.answer_label)}
            for item in clarifying_answers
        ]
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
    ]


class InferenceClient:
    """OpenAI-compatible (+ Ollama /api/chat fallback) client for MedGemma."""

    def __init__(
        self,
        config: InferenceConfig | None = None,
        *,
        circuit_breaker: CircuitBreaker | None = None,
        transport: httpx.BaseTransport | None = None,
    ):
        self.config = config or InferenceConfig.from_env()
        self.circuit_breaker = circuit_breaker or CircuitBreaker()
        self._transport = transport

    @property
    def configured(self) -> bool:
        return bool(self.config.base_url)

    def probe_health(self) -> tuple[bool, str]:
        if not self.configured:
            return False, "MEDGEMMA_BASE_URL not configured (deterministic fallback active)"
        if self.circuit_breaker.is_open():
            return False, "Circuit breaker open after repeated errors"
        headers = {}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        base = self.config.base_url or ""
        candidates = [f"{base}/models"]
        if base.endswith("/v1"):
            candidates.append(f"{base[:-3]}/api/tags")
        try:
            with httpx.Client(timeout=2.0, transport=self._transport) as client:
                for url in candidates:
                    res = client.get(url, headers=headers)
                    if res.status_code < 400:
                        return True, f"Reachable ({self.config.model})"
            return False, f"Endpoint responded HTTP {res.status_code}"
        except httpx.HTTPError:
            return False, "Endpoint unreachable"

    def _post_completion(self, client: httpx.Client, headers: dict[str, str], messages: list[dict[str, str]]) -> str:
        base = self.config.base_url or ""
        endpoint = f"{base}/chat/completions"
        request_body = {
            "model": self.config.model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": messages,
        }
        response = client.post(endpoint, headers=headers, json=request_body)
        if response.status_code == 404 and not base.endswith("/v1"):
            # Automatic fallback to Ollama native /api/chat when base URL points directly to Ollama root.
            ollama_res = client.post(
                f"{base}/api/chat",
                headers=headers,
                json={"model": self.config.model, "messages": messages, "format": "json", "stream": False},
            )
            if ollama_res.status_code >= 400:
                raise InferenceUnavailableError("ai_http_error", f"MedGemma returned HTTP {ollama_res.status_code}.")
            envelope = ollama_res.json()
            content = envelope.get("message", {}).get("content")
            if not isinstance(content, str):
                raise ValueError("Missing Ollama message content")
            return content

        if response.status_code >= 400:
            raise InferenceUnavailableError("ai_http_error", f"MedGemma returned HTTP {response.status_code}.")
        envelope = response.json()
        content = envelope["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            raise ValueError("Missing text message content")
        return content

    def analyze_symptoms(
        self,
        *,
        transcript: str,
        clarifying_answers: list[s.IntakeClarifyingAnswer],
        allowed_categories: dict[str, str],
        finalize: bool,
        db: Session | None = None,
    ) -> GroundedNavigation:
        if not self.configured:
            raise InferenceUnavailableError("ai_unconfigured", "MEDGEMMA_BASE_URL is not configured.")
        if self.circuit_breaker.is_open():
            raise InferenceUnavailableError("circuit_open", "MedGemma circuit breaker is temporarily open.")

        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"

        messages = build_navigation_messages(
            transcript=transcript,
            clarifying_answers=clarifying_answers,
            allowed_categories=allowed_categories,
            finalize=finalize,
        )

        try:
            with httpx.Client(timeout=self.config.timeout_seconds, transport=self._transport) as client:
                content = self._post_completion(client, headers, messages)
        except InferenceUnavailableError:
            self.circuit_breaker.record_failure()
            raise
        except httpx.TimeoutException as exc:
            self.circuit_breaker.record_failure()
            raise InferenceUnavailableError("ai_timeout", "MedGemma request timed out.") from exc
        except httpx.HTTPError as exc:
            self.circuit_breaker.record_failure()
            raise InferenceUnavailableError("ai_network_error", "MedGemma endpoint could not be reached.") from exc
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            self.circuit_breaker.record_failure()
            raise InferenceUnavailableError("ai_invalid_schema", "MedGemma output did not match required JSON schema.") from exc

        try:
            parsed = _extract_json_object(content)
            payload = MedGemmaNavigationPayload.model_validate(parsed)
        except (ValueError, ValidationError, json.JSONDecodeError) as exc:
            self.circuit_breaker.record_failure()
            raise InferenceUnavailableError("ai_invalid_schema", "MedGemma output did not match required JSON schema.") from exc

        self.circuit_breaker.record_success()

        clarifying = [
            s.ClarifyingQuestion(
                id=question.id,
                prompt_en=question.prompt_en,
                prompt_bn=question.prompt_bn or question.prompt_en,
                options=[
                    s.ClarifyingQuestionOption(
                        value=opt.value,
                        label_en=opt.label_en,
                        label_bn=opt.label_bn or opt.label_en,
                    )
                    for opt in question.options
                ],
            )
            for question in payload.follow_up_questions
        ]

        return validate_and_ground_navigation(
            transcript=transcript,
            clarifying_answers=clarifying_answers,
            allowed_categories=allowed_categories,
            candidate_category_id=payload.candidate_care_category_id,
            detected_symptoms=payload.detected_symptoms,
            urgency_flag=payload.urgency_flag,
            red_flags_detected=payload.red_flags_detected,
            uncertainty_level=_confidence_to_uncertainty(payload.confidence),
            clarifying_questions=clarifying,
            explanation_en=payload.explanation_en,
            explanation_bn=payload.explanation_bn,
            llm_model=self.config.model,
            finalize=finalize,
            db=db,
            llm_visit_prep_en=payload.visit_prep_questions_en,
        )
