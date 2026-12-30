import argparse
import json
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from . import assessments, models as m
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


def seed_platform_directory(db: Session):
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    for row in fixture["facilities"]:
        db.execute(text("""
            INSERT INTO aurore.localities (division, district, area_name)
            VALUES ('Dhaka', :district, 'Demo locality')
            ON CONFLICT (division, district, area_name) DO NOTHING
        """), {"district": row["district"]})
        db.execute(text("""
            INSERT INTO aurore.facilities (facility_id, name, facility_type, locality_id, address, is_demo)
            SELECT :id, :name, 'clinic', locality_id, 'Fictional address for demonstration', true
              FROM aurore.localities
             WHERE division = 'Dhaka' AND district = :district AND area_name = 'Demo locality'
            ON CONFLICT (facility_id) DO NOTHING
        """), {
            "id": uuid5(NAMESPACE_URL, f"urn:aurore:demo-facility:{row['id']}"),
            "name": row["name"], "district": row["district"],
        })


def main():
    parser = argparse.ArgumentParser(description="Seed local synthetic Aurore records.")
    parser.add_argument("--as-of", type=date.fromisoformat, default=datetime.now(UTC).date(),
                        help="UTC reference date for demo slot times (YYYY-MM-DD)")
    args = parser.parse_args()
    engine = make_engine(database_url())
    try:
        with Session(engine) as db, db.begin():
            seed(db, args.as_of)
            seed_platform_directory(db)
    finally:
        engine.dispose()
    print(f"Seeded local synthetic demo data (slot reference: {args.as_of}).")


if __name__ == "__main__":
    main()
