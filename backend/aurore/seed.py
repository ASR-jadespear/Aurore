import argparse
import json
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from . import assessments, core_seed, models as m
from .db import database_url, make_engine
from .schemas import SubmitAnswer

FIXTURE = Path(__file__).with_name("demo_data.json")


def add(db, model, rows):
    if rows:
        db.execute(insert(model).values(rows).on_conflict_do_nothing())


def seed(db: Session, as_of: date):
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    add(db, m.Patient, [{"id": assessments.DEMO_PATIENT_ID, "name": "Alex Taylor"}])
    add(db, m.Specialty, fixture["specialties"])
    add(db, m.Category, [{k: row[k] for k in ("id", "label")} for row in fixture["categories"]])
    specialty_ids = {row["name"]: row["id"] for row in fixture["specialties"]}
    add(db, m.CategorySpecialty, [{"category_id": row["id"], "specialty_id": specialty_ids[row["specialty"]],
                                  "position": 0} for row in fixture["categories"]])
    add(db, m.Question, [{k: row[k] for k in ("id", "title", "description")} for row in fixture["questions"]])
    add(db, m.QuestionOption, [
        {**option, "question_id": row["id"], "position": position}
        for row in fixture["questions"] for position, option in enumerate(row["options"])
    ])
    add(db, m.ConsultationRule, [{"id": row["id"], "category_id": row["categoryId"], "explanation": row["explanation"]}
                                 for row in fixture["rules"]])
    add(db, m.RuleOption, [
        {"rule_id": row["id"], "question_id": condition["questionId"], "option_value": value}
        for row in fixture["rules"] for condition in row["when"] for value in condition["optionValues"]
    ])
    add(db, m.RuleEvidence, [
        {"rule_id": row["id"], "question_id": question_id}
        for row in fixture["rules"] for question_id in row["evidenceQuestionIds"]
    ])
    config = fixture["questionnaire"]
    add(db, m.Questionnaire, [{"id": assessments.DEMO_QUESTIONNAIRE_ID, "first_question_id": config["firstQuestionId"],
                              "concern_question_id": config["concernQuestionId"], "fallback_rule_id": config["fallbackRuleId"]}])
    add(db, m.QuestionTransition, [
        {"question_id": row["questionId"], "option_value": row["optionValue"],
         "next_question_id": row["target"]["id"] if row["target"]["kind"] == "question" else None,
         "rule_id": row["target"]["id"] if row["target"]["kind"] == "result" else None}
        for row in fixture["transitions"]
    ])
    add(db, m.Facility, fixture["facilities"])
    add(db, m.Doctor, [{"id": row["id"], "name": row["name"], "initials": row["initials"],
                        "facility_id": row["facilityId"]} for row in fixture["doctors"]])
    add(db, m.DoctorSpecialty, [{"doctor_id": row["doctorId"], "specialty_id": row["specialtyId"], "role": row["role"]}
                                for row in fixture["doctorSpecialties"]])

    shift = as_of - datetime.fromisoformat(fixture["slotReference"]).date()
    slots = insert(m.AvailableSlot).values([
        {"id": row["id"], "doctor_id": row["doctorId"], "starts_at": datetime.fromisoformat(row["startsAt"]) + shift,
         "status": row["status"]} for row in fixture["slots"]
    ])
    db.execute(slots.on_conflict_do_update(index_elements=[m.AvailableSlot.id], set_={"starts_at": slots.excluded.starts_at}))

    sample_sessions = (
        ("2026-11-24T09:30:00+06:00", ("general", "checkup", "wellness")),
        ("2026-11-12T14:15:00+06:00", ("eye", "vision", "check")),
    )
    for session_id, (timestamp, choices) in zip(assessments.SEEDED_ASSESSMENT_IDS, sample_sessions, strict=True):
        if db.get(m.AssessmentSession, session_id) is not None:
            continue
        started = datetime.fromisoformat(timestamp)
        assignment = assessments.start(db, assessments.DEMO_PATIENT_ID, session_id=session_id, now=started)
        for answer in choices:
            assessments.submit(db, assignment, SubmitAnswer(question_id=assignment.current_question_id,
                               option_value=answer, revision=assignment.revision), now=started)

    lexicon_rows = [
        # Eye care
        {"id": "eye-blurry-en", "category_id": "eye", "concept": "Blurry or changed vision", "alias_text": "blurry vision", "language": "en", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        {"id": "eye-dry-en", "category_id": "eye", "concept": "Eye redness, dryness, or discomfort", "alias_text": "dry eyes", "language": "en", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        {"id": "eye-strain-en", "category_id": "eye", "concept": "Eyewear or screen eye strain", "alias_text": "screen eye strain", "language": "en", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        {"id": "eye-jhapsa-mixed", "category_id": "eye", "concept": "Blurry or changed vision", "alias_text": "chokhe jhapsa", "language": "mixed", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        {"id": "eye-betha-mixed", "category_id": "eye", "concept": "Eye redness, dryness, or discomfort", "alias_text": "chokhe betha", "language": "mixed", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        {"id": "eye-choshma-mixed", "category_id": "eye", "concept": "Eyewear or screen eye strain", "alias_text": "choshma lagbe", "language": "mixed", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        {"id": "eye-jhapsa-bn", "category_id": "eye", "concept": "Blurry or changed vision", "alias_text": "চোখে ঝাপসা", "language": "bn", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        {"id": "eye-betha-bn", "category_id": "eye", "concept": "Eye redness, dryness, or discomfort", "alias_text": "চোখে ব্যথা", "language": "bn", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        # Skin care
        {"id": "skin-rash-en", "category_id": "skin", "concept": "Skin rash or bumps", "alias_text": "skin rash", "language": "en", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        {"id": "skin-itch-en", "category_id": "skin", "concept": "Skin itching or dryness", "alias_text": "itchy skin", "language": "en", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        {"id": "skin-acne-en", "category_id": "skin", "concept": "Acne, skin tone, or routine concern", "alias_text": "acne breakout", "language": "en", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        {"id": "skin-chulkani-mixed", "category_id": "skin", "concept": "Skin itching or dryness", "alias_text": "twok chulkani", "language": "mixed", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        {"id": "skin-fuskuri-mixed", "category_id": "skin", "concept": "Skin rash or bumps", "alias_text": "gaye fuskuri", "language": "mixed", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        {"id": "skin-chulkani-bn", "category_id": "skin", "concept": "Skin itching or dryness", "alias_text": "ত্বকে চুলকানি", "language": "bn", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        {"id": "skin-rash-bn", "category_id": "skin", "concept": "Skin rash or bumps", "alias_text": "লাল র‍্যাশ", "language": "bn", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        # General consultation
        {"id": "gen-fever-en", "category_id": "general", "concept": "Fever or chills", "alias_text": "fever and chills", "language": "en", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        {"id": "gen-headache-en", "category_id": "general", "concept": "Headache or body ache", "alias_text": "headache fatigue", "language": "en", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        {"id": "gen-cough-en", "category_id": "general", "concept": "Cough, cold, or sore throat", "alias_text": "cough sore throat", "language": "en", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        {"id": "gen-matha-mixed", "category_id": "general", "concept": "Headache or body ache", "alias_text": "matha betha", "language": "mixed", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        {"id": "gen-jor-mixed", "category_id": "general", "concept": "Fever or chills", "alias_text": "jwor kashi", "language": "mixed", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        {"id": "gen-pet-mixed", "category_id": "general", "concept": "Stomach discomfort or nausea", "alias_text": "pete betha", "language": "mixed", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        {"id": "gen-matha-bn", "category_id": "general", "concept": "Headache or body ache", "alias_text": "মাথা ব্যথা", "language": "bn", "is_red_flag": False, "red_flag_code": None, "red_flag_label": None},
        # Urgent red flags (safety escalation)
        {"id": "rf-chest-en", "category_id": "general", "concept": "Chest pain or pressure", "alias_text": "chest pain", "language": "en", "is_red_flag": True, "red_flag_code": "chest_pain_or_pressure", "red_flag_label": "Chest pain or pressure"},
        {"id": "rf-breath-en", "category_id": "general", "concept": "Severe breathing difficulty", "alias_text": "shortness of breath", "language": "en", "is_red_flag": True, "red_flag_code": "breathing_distress", "red_flag_label": "Severe breathing difficulty"},
        {"id": "rf-chest-mixed", "category_id": "general", "concept": "Chest pain or pressure", "alias_text": "buke betha", "language": "mixed", "is_red_flag": True, "red_flag_code": "chest_pain_or_pressure", "red_flag_label": "Chest pain or pressure"},
        {"id": "rf-chest-mixed-2", "category_id": "general", "concept": "Chest pain or pressure", "alias_text": "buke byatha", "language": "mixed", "is_red_flag": True, "red_flag_code": "chest_pain_or_pressure", "red_flag_label": "Chest pain or pressure"},
        {"id": "rf-chest-mixed-3", "category_id": "general", "concept": "Chest pain or pressure", "alias_text": "bukhe betha", "language": "mixed", "is_red_flag": True, "red_flag_code": "chest_pain_or_pressure", "red_flag_label": "Chest pain or pressure"},
        {"id": "rf-breath-mixed", "category_id": "general", "concept": "Severe breathing difficulty", "alias_text": "shashkosto", "language": "mixed", "is_red_flag": True, "red_flag_code": "breathing_distress", "red_flag_label": "Severe breathing difficulty"},
        {"id": "rf-chest-bn", "category_id": "general", "concept": "Chest pain or pressure", "alias_text": "বুকে ব্যথা", "language": "bn", "is_red_flag": True, "red_flag_code": "chest_pain_or_pressure", "red_flag_label": "Chest pain or pressure"},
        {"id": "rf-breath-bn", "category_id": "general", "concept": "Severe breathing difficulty", "alias_text": "শ্বাসকষ্ট", "language": "bn", "is_red_flag": True, "red_flag_code": "breathing_distress", "red_flag_label": "Severe breathing difficulty"},
    ]
    add(db, m.SymptomLexicon, lexicon_rows)
    core_seed.seed_core(db, as_of)


def main():
    parser = argparse.ArgumentParser(description="Seed local synthetic Aurore records.")
    parser.add_argument("--as-of", type=date.fromisoformat, default=datetime.now(UTC).date(),
                        help="UTC reference date for demo slot times (YYYY-MM-DD)")
    args = parser.parse_args()
    engine = make_engine(database_url())
    try:
        with Session(engine) as db, db.begin():
            seed(db, args.as_of)
    finally:
        engine.dispose()
    print(f"Seeded local synthetic demo data (slot reference: {args.as_of}).")


if __name__ == "__main__":
    main()
