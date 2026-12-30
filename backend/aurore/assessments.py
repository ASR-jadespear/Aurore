from collections import defaultdict
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import models as m
from . import schemas as s

DEMO_PATIENT_ID = "demo-alex"
DEMO_QUESTIONNAIRE_ID = "aurore-v01"
SEEDED_ASSESSMENT_IDS = (
    UUID("00000000-0000-4000-8000-000000000001"),
    UUID("00000000-0000-4000-8000-000000000002"),
)


def require_demo_patient(db: Session, patient_id: str):
    if patient_id != DEMO_PATIENT_ID or db.get(m.Patient, patient_id) is None:
        raise HTTPException(404, "Demo patient not found")


def start(db: Session, patient_id: str, *, session_id: UUID | None = None, now: datetime | None = None):
    require_demo_patient(db, patient_id)
    questionnaire = db.get(m.Questionnaire, DEMO_QUESTIONNAIRE_ID)
    if questionnaire is None:
        raise HTTPException(503, "Demo questionnaire has not been seeded")
    assessment = m.AssessmentSession(
        id=session_id or uuid4(), patient_id=patient_id, questionnaire_id=questionnaire.id,
        started_at=now or datetime.now(UTC), current_question_id=questionnaire.first_question_id,
        revision=0,
    )
    db.add(assessment)
    db.flush()
    return assessment


def find_session(db: Session, session_id: UUID, *, write=False):
    assessment = db.scalar(select(m.AssessmentSession).where(
        m.AssessmentSession.id == session_id, m.AssessmentSession.patient_id == DEMO_PATIENT_ID,
    ).with_for_update(read=not write))
    if assessment is None:
        raise HTTPException(404, "Assessment not found")
    return assessment


def recorded_answers(db: Session, assessment: m.AssessmentSession) -> list[s.Answer]:
    rows = db.execute(select(m.AssessmentAnswer, m.Question.title, m.QuestionOption.label)
        .select_from(m.AssessmentAnswer).join(
        m.QuestionOption,
        (m.QuestionOption.question_id == m.AssessmentAnswer.question_id) &
        (m.QuestionOption.value == m.AssessmentAnswer.option_value),
    ).join(m.Question, m.Question.id == m.AssessmentAnswer.question_id).where(
        m.AssessmentAnswer.session_id == assessment.id,
    ).order_by(m.AssessmentAnswer.position))
    return [s.Answer(question_id=row.question_id, question=title, value=row.option_value, label=label)
            for row, title, label in rows]


def question_view(db: Session, assessment: m.AssessmentSession, question_id: str | None = None):
    if assessment.completed_at is not None:
        raise HTTPException(409, "Assessment is complete")
    answers = recorded_answers(db, assessment)
    question_id = question_id or assessment.current_question_id
    index = next((i for i, answer in enumerate(answers) if answer.question_id == question_id), len(answers))
    if index == len(answers) and question_id != assessment.current_question_id:
        raise HTTPException(409, "Question is not on the current assessment path")
    question = db.get(m.Question, question_id)
    options = db.scalars(select(m.QuestionOption).where(
        m.QuestionOption.question_id == question_id,
    ).order_by(m.QuestionOption.position)).all()
    return s.ActiveAssessment(
        id=assessment.id, revision=assessment.revision, number=index + 1, answers=answers,
        selected=answers[index].value if index < len(answers) else None,
        question=s.Question(id=question.id, title=question.title, description=question.description,
                            options=[s.Option.model_validate(option) for option in options]),
    )


def rule_matches(db: Session, rule_id: str, choices: dict[str, str]):
    conditions = defaultdict(set)
    for question, value in db.execute(select(m.RuleOption.question_id, m.RuleOption.option_value)
                                      .where(m.RuleOption.rule_id == rule_id)):
        conditions[question].add(value)
    return all(choices.get(question) in options for question, options in conditions.items())


def submit(db: Session, assessment: m.AssessmentSession, request: s.SubmitAnswer, *, now: datetime | None = None):
    if assessment.completed_at is not None:
        raise HTTPException(409, "Assessment is complete")
    if request.revision != assessment.revision:
        raise HTTPException(409, "Assessment changed. Reload the current question.")

    answers = recorded_answers(db, assessment)
    index = next((i for i, answer in enumerate(answers) if answer.question_id == request.question_id), len(answers))
    if index == len(answers) and request.question_id != assessment.current_question_id:
        raise HTTPException(409, "Question is not on the current assessment path")
    if db.get(m.QuestionOption, (request.question_id, request.option_value)) is None:
        raise HTTPException(422, "Option is not allowed for this question")

    unchanged = index < len(answers) and answers[index].value == request.option_value
    if unchanged:
        next_id = answers[index + 1].question_id if index + 1 < len(answers) else assessment.current_question_id
        return question_view(db, assessment, next_id)

    transition = db.get(m.QuestionTransition, (request.question_id, request.option_value))
    next_id = transition.next_question_id if transition else None
    choices = {answer.question_id: answer.value for answer in answers[:index]}
    choices[request.question_id] = request.option_value
    if next_id in choices:
        raise HTTPException(409, "The configured transition revisits a question")

    if next_id is None:
        questionnaire = db.get(m.Questionnaire, assessment.questionnaire_id)
        rule_id = transition.rule_id if transition else questionnaire.fallback_rule_id
        if not rule_matches(db, rule_id, choices):
            rule_id = questionnaire.fallback_rule_id
            if not rule_matches(db, rule_id, choices):
                raise HTTPException(503, "No matching demo result is configured")

    if index < len(answers):
        db.get(m.AssessmentAnswer, (assessment.id, index)).option_value = request.option_value
        db.execute(delete(m.AssessmentAnswer).where(
            m.AssessmentAnswer.session_id == assessment.id, m.AssessmentAnswer.position > index,
        ))
    else:
        db.add(m.AssessmentAnswer(session_id=assessment.id, position=index,
                                  question_id=request.question_id, option_value=request.option_value))
    assessment.revision += 1
    assessment.current_question_id = next_id
    if next_id is None:
        assessment.result_rule_id = rule_id
        assessment.completed_at = now or datetime.now(UTC)
    db.flush()
    return question_view(db, assessment) if next_id else completed_view(db, assessment)


def _trace_summary(db: Session, session_id: UUID) -> s.IntakeTraceSummary | None:
    trace = db.scalar(
        select(m.AiIntakeTrace)
        .where(m.AiIntakeTrace.session_id == session_id)
        .order_by(m.AiIntakeTrace.created_at.desc())
        .limit(1)
    )
    if trace is None:
        return None
    clarifying = [
        s.IntakeClarifyingAnswer.model_validate(item)
        for item in (trace.clarifying_qa_json or [])
        if isinstance(item, dict)
    ]
    reasoning_obj = None
    if isinstance(trace.reasoning_json, dict) and trace.reasoning_json:
        try:
            reasoning_obj = s.IntakeReasoningDetails.model_validate(trace.reasoning_json)
        except Exception:
            reasoning_obj = None
    return s.IntakeTraceSummary(
        trace_id=trace.id,
        input_channel=trace.input_channel,
        asr_model=trace.asr_model,
        detected_language=trace.detected_language,
        user_verified_transcript=trace.user_verified_transcript,
        extracted_symptoms=list(trace.extracted_symptoms_json or []),
        llm_model=trace.llm_model,
        prompt_version=trace.prompt_version,
        urgency_flag=trace.urgency_flag,
        red_flags_triggered=trace.red_flags_triggered,
        red_flags=list(trace.red_flags_json or []),
        uncertainty_level=trace.uncertainty_level,
        fallback_used=trace.fallback_used,
        fallback_reason=trace.fallback_reason,
        explanation_en=trace.explanation_en,
        explanation_bn=trace.explanation_bn,
        clarifying_answers=clarifying,
        reasoning=reasoning_obj,
    )


def completed_view(db: Session, assessment: m.AssessmentSession):
    if assessment.completed_at is None:
        raise HTTPException(409, "Assessment is still in progress")
    rule = db.get(m.ConsultationRule, assessment.result_rule_id)
    questionnaire = db.get(m.Questionnaire, assessment.questionnaire_id)
    category = db.get(m.Category, rule.category_id)
    specialty = db.scalar(select(m.Specialty.name).join(m.CategorySpecialty).where(
        m.CategorySpecialty.category_id == category.id,
    ).order_by(m.CategorySpecialty.position).limit(1))
    evidence = set(db.scalars(select(m.RuleEvidence.question_id).where(m.RuleEvidence.rule_id == rule.id)))
    answers = recorded_answers(db, assessment)
    trace = _trace_summary(db, assessment.id)
    return s.CompletedAssessment(
        id=assessment.id, started_at=assessment.started_at.astimezone(UTC),
        completed_at=assessment.completed_at.astimezone(UTC), answers=answers,
        intake_mode=assessment.intake_mode,
        input_channel=assessment.input_channel,
        intake_trace=trace,
        result=s.Result(
            category=s.Category(id=category.id, label=category.label, specialty=specialty or ""),
            concern=next((answer for answer in answers if answer.question_id == questionnaire.concern_question_id), None),
            relevant_answers=[answer for answer in answers if answer.question_id in evidence],
            rule=s.Rule(id=rule.id, explanation=rule.explanation),
        ),
    )


def history(db: Session, patient_id: str):
    require_demo_patient(db, patient_id)
    sessions = db.scalars(select(m.AssessmentSession).where(
        m.AssessmentSession.patient_id == patient_id, m.AssessmentSession.completed_at.is_not(None),
    ).order_by(m.AssessmentSession.completed_at.desc(), m.AssessmentSession.id))
    return [completed_view(db, assessment) for assessment in sessions]


def reset_demo(db: Session, patient_id: str):
    require_demo_patient(db, patient_id)
    db.execute(delete(m.Appointment).where(m.Appointment.patient_id == patient_id))
    db.execute(delete(m.AiIntakeTrace).where(m.AiIntakeTrace.patient_id == patient_id))
    db.execute(delete(m.AssessmentSession).where(
        m.AssessmentSession.patient_id == patient_id,
        m.AssessmentSession.id.not_in(SEEDED_ASSESSMENT_IDS),
    ))
    return history(db, patient_id)
