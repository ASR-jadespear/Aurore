from datetime import UTC, datetime
import time
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import assessments, models as m, schemas as s
from .inference import InferenceClient, InferenceUnavailableError, PROMPT_VERSION
from .safety import (
    WATCH_OUT_SIGNS,
    GroundedNavigation,
    combine_intake_text,
    detect_language,
    detect_red_flags,
    deterministic_symptom_analyze,
    extract_modifiers,
    split_affirmative_and_negated,
)


def _load_allowed_categories(db: Session) -> dict[str, m.Category]:
    categories = db.scalars(select(m.Category).order_by(m.Category.id)).all()
    if not categories:
        raise HTTPException(503, "Demo consultation categories have not been seeded")
    return {category.id: category for category in categories}


def _category_schema(db: Session, category: m.Category) -> s.Category:
    specialty = db.scalar(
        select(m.Specialty.name)
        .join(m.CategorySpecialty)
        .where(m.CategorySpecialty.category_id == category.id)
        .order_by(m.CategorySpecialty.position)
        .limit(1)
    )
    return s.Category(id=category.id, label=category.label, specialty=specialty or "")


def _resolve_grounded_rule(
    db: Session,
    questionnaire: m.Questionnaire,
    navigation: GroundedNavigation,
) -> m.ConsultationRule:
    preferred_id = (
        "safety-urgent-escalation"
        if navigation.red_flags_triggered
        else f"ai-{navigation.mapped_category_id}-navigation"
    )
    rule = db.get(m.ConsultationRule, preferred_id)
    if rule is not None:
        return rule

    category_rule = db.scalar(
        select(m.ConsultationRule)
        .where(m.ConsultationRule.category_id == navigation.mapped_category_id)
        .order_by(m.ConsultationRule.id)
        .limit(1)
    )
    if category_rule is not None:
        return category_rule

    fallback_rule = db.get(m.ConsultationRule, questionnaire.fallback_rule_id)
    if fallback_rule is None:
        raise HTTPException(503, "No consultation rules are configured in the database")
    return fallback_rule


def analyze_symptoms(
    db: Session,
    body: s.SymptomIntakeRequest,
    inference_client: InferenceClient,
    *,
    now: datetime | None = None,
) -> s.ClarifyingIntakeResponse | s.CompletedIntakeResponse:
    assessments.require_demo_patient(db, body.patient_id)
    questionnaire = db.get(m.Questionnaire, assessments.DEMO_QUESTIONNAIRE_ID)
    if questionnaire is None:
        raise HTTPException(503, "Demo questionnaire has not been seeded")

    categories_by_id = _load_allowed_categories(db)
    allowed_labels = {cat_id: cat.label for cat_id, cat in categories_by_id.items()}
    started_perf = time.perf_counter()

    # Step A: Deterministic Red-Flag Pre-Screen ALWAYS runs before any LLM call.
    combined_text = combine_intake_text(body.transcript, body.clarifying_answers)
    _, negated = split_affirmative_and_negated(combined_text)
    modifiers = extract_modifiers(combined_text, body.clarifying_answers, negated)
    pre_red_flags = detect_red_flags(combined_text, db=db)

    if pre_red_flags.triggered:
        watch_en, watch_bn = WATCH_OUT_SIGNS["general"]
        navigation = GroundedNavigation(
            detected_language=body.detected_language or detect_language(body.transcript),
            extracted_symptoms=pre_red_flags.labels_en,
            urgency_flag="urgent_escalation",
            red_flags_triggered=True,
            red_flags=pre_red_flags.flags,
            uncertainty_level="low",
            mapped_category_id="general" if "general" in categories_by_id else next(iter(categories_by_id)),
            clarifying_questions=[],
            explanation_en=pre_red_flags.explanation_en,
            explanation_bn=pre_red_flags.explanation_bn,
            fallback_used=False,
            fallback_reason=None,
            llm_model="deterministic-safety-gate",
            reasoning=s.IntakeReasoningDetails(
                clinical_summary_en=f"Immediate safety gate triggered on warning signs: {', '.join(pre_red_flags.labels_en)}.",
                clinical_summary_bn=f"জরুরি সতর্কতা লক্ষণ শনাক্ত হয়েছে: {', '.join(pre_red_flags.labels_en)}।",
                urgency_rationale_en="Urgent warning criteria matched; immediate in-person emergency evaluation required.",
                urgency_rationale_bn="জরুরি সতর্কতার শর্ত মিলেছে; অবিলম্বে সরাসরি জরুরি চিকিৎসা প্রয়োজন।",
                category_scores=[],
                modifiers=modifiers,
                visit_prep_questions_en=["Share onset time and warning symptoms immediately upon arrival at emergency care."],
                visit_prep_questions_bn=["জরুরি বিভাগে পৌঁছে লক্ষণ শুরুর সময় ও সতর্কতার বিবরণ জানান।"],
                watch_out_signs_en=watch_en,
                watch_out_signs_bn=watch_bn,
                clarifying_round=1,
            ),
        )
        intake_mode = "safety_escalation"
    else:
        # Step B: Attempt MedGemma via InferenceAdapter; deterministically fall back on any failure.
        try:
            navigation = inference_client.analyze_symptoms(
                transcript=body.transcript,
                clarifying_answers=body.clarifying_answers,
                allowed_categories=allowed_labels,
                finalize=body.finalize,
                db=db,
            )
            intake_mode = "safety_escalation" if navigation.red_flags_triggered else "medgemma_assisted"
        except InferenceUnavailableError as exc:
            navigation = deterministic_symptom_analyze(
                body.transcript,
                body.clarifying_answers,
                allowed_labels,
                db=db,
                finalize=body.finalize,
                fallback_reason=exc.reason,
                fallback_used=True,
            )
            intake_mode = "safety_escalation" if navigation.red_flags_triggered else "deterministic_rule"

    detected_language = body.detected_language or navigation.detected_language
    elapsed_ms = max(0, int((time.perf_counter() - started_perf) * 1000))

    # Return interactive clarifying taps before persisting if not finalizing and no red flags triggered.
    if not body.finalize and not navigation.red_flags_triggered and navigation.clarifying_questions:
        prelim_cat = categories_by_id.get(navigation.mapped_category_id)
        return s.ClarifyingIntakeResponse(
            detected_language=detected_language,
            extracted_symptoms=navigation.extracted_symptoms,
            urgency_flag=navigation.urgency_flag,
            red_flags_triggered=False,
            red_flags=[],
            uncertainty_level=navigation.uncertainty_level,
            preliminary_category=_category_schema(db, prelim_cat) if prelim_cat else None,
            clarifying_questions=navigation.clarifying_questions,
            explanation_en=navigation.explanation_en,
            explanation_bn=navigation.explanation_bn,
            llm_model=navigation.llm_model,
            fallback_used=navigation.fallback_used,
            fallback_reason=navigation.fallback_reason,
            reasoning=navigation.reasoning,
        )

    # Step C: Finalize and persist completed AssessmentSession + AiIntakeTrace atomically.
    rule = _resolve_grounded_rule(db, questionnaire, navigation)
    timestamp = now or datetime.now(UTC)
    session_id = uuid4()
    trace_id = uuid4()

    session_row = m.AssessmentSession(
        id=session_id,
        patient_id=body.patient_id,
        questionnaire_id=questionnaire.id,
        started_at=timestamp,
        completed_at=timestamp,
        current_question_id=None,
        result_rule_id=rule.id,
        revision=1,
        intake_mode=intake_mode,
        input_channel=body.input_channel,
    )
    db.add(session_row)
    db.flush()

    reasoning_payload = navigation.reasoning.model_dump(by_alias=False) if navigation.reasoning else {}

    trace_row = m.AiIntakeTrace(
        id=trace_id,
        session_id=session_id,
        patient_id=body.patient_id,
        input_channel=body.input_channel,
        asr_model=body.asr_model,
        detected_language=detected_language,
        user_verified_transcript=body.transcript,
        clarifying_qa_json=[item.model_dump(by_alias=False) for item in body.clarifying_answers],
        extracted_symptoms_json=navigation.extracted_symptoms,
        llm_model=navigation.llm_model,
        prompt_version=inference_client.config.prompt_version or PROMPT_VERSION,
        urgency_flag=navigation.urgency_flag,
        red_flags_triggered=navigation.red_flags_triggered,
        red_flags_json=navigation.red_flags,
        uncertainty_level=navigation.uncertainty_level,
        mapped_category_id=rule.category_id,
        fallback_used=navigation.fallback_used,
        fallback_reason=navigation.fallback_reason,
        explanation_en=navigation.explanation_en,
        explanation_bn=navigation.explanation_bn,
        reasoning_json=reasoning_payload,
        latency_ms=elapsed_ms,
        created_at=timestamp,
    )
    db.add(trace_row)
    db.flush()

    completed = assessments.completed_view(db, session_row)
    return s.CompletedIntakeResponse(assessment=completed)
