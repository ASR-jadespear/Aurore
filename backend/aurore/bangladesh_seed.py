"""Generate and optionally insert the local Bangladesh synthetic dataset."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
import ipaddress
import json
import os
from pathlib import Path
from random import Random
import socket
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import column, make_url, select, table, text, tuple_
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from . import core_models as core, models as demo
from .auth import hash_password
from .db import database_url, make_engine


GEOGRAPHY = Path(__file__).with_name("bangladesh_geography.json")
DEMO_FIXTURE = Path(__file__).with_name("demo_data.json")
NAMESPACE = uuid5(NAMESPACE_URL, "urn:aurore:bangladesh-synthetic:v1")
MARKER = "aurore-bangladesh-seed-local-v1"
LABEL = "[Aurore Synthetic]"
EMAIL_DOMAIN = "bangladesh.aurore.invalid"
# All supported seed dates use modern Bangladesh Standard Time (UTC+06).
DHAKA = timezone(timedelta(hours=6), "Asia/Dhaka")
HISTORY_START = datetime(2025, 1, 6, 10, tzinfo=DHAKA)
SLOT_LENGTH = timedelta(minutes=30)
SPECIALTIES = ("General medicine", "Dermatology", "Ophthalmology")
GIVEN_NAMES = (
    "Afsana", "Anika", "Arif", "Ayesha", "Farhana", "Fariha", "Fahim",
    "Hasan", "Ishrat", "Jannat", "Jui", "Kakon", "Labiba", "Mahin",
    "Meghla", "Mousumi", "Nabila", "Nafis", "Nuzhat", "Rafi", "Rashed",
    "Ritu", "Sadia", "Sami", "Sanjida", "Sayeed", "Sharmin", "Tamim", "Tania",
)
FAMILY_NAMES = (
    "Ahmed", "Alam", "Bhuiyan", "Chowdhury", "Dewan", "Haque", "Hasan", "Hossain",
    "Islam", "Khan", "Majumder", "Miah", "Rahman", "Sarkar", "Talukder", "Uddin", "Zaman",
)
OTHER_GIVEN_NAMES = ("Anik", "Bijoy", "Chaitali", "Debashish", "Mitali", "Pranab", "Shreya", "Sohini")
OTHER_FAMILY_NAMES = ("Basu", "Chakraborty", "Das", "Karmakar", "Mitra", "Paul", "Roy", "Saha", "Sen")
FACILITY_ROOTS = ("Kashphul", "Nokshi", "Shapla", "Shimul", "Shiuli", "Palash")
FACILITY_TYPES = (("clinic", "Care Clinic"), ("hospital", "Community Hospital"),
                  ("diagnostic_center", "Diagnostics & Consultation Centre"))
SERVICES = (
    ("General consultations", "সাধারণ পরামর্শ"),
    ("Skin consultations", "ত্বকের পরামর্শ"),
    ("Eye consultations", "চক্ষু পরামর্শ"),
)


@dataclass(frozen=True)
class Settings:
    patients: int
    localities: int
    facilities: int
    doctors: int
    slots: int
    seed: int
    as_of: date
    horizon_days: int


@dataclass(frozen=True)
class Locality:
    division: str
    district: str
    area: str


@dataclass(frozen=True)
class Facility:
    id: UUID
    locality: Locality
    name: str
    kind: str


@dataclass(frozen=True)
class Doctor:
    id: UUID
    number: int
    name: str
    initials: str
    facility: Facility
    specialty: int


@dataclass(frozen=True)
class Patient:
    number: int
    name: str
    district: str
    birth_year: int
    language: str


@dataclass(frozen=True)
class Slot:
    id: UUID
    doctor: Doctor
    surface: str
    start: datetime


@dataclass(frozen=True)
class Plan:
    localities: list[Locality]
    facilities: list[Facility]
    doctors: list[Doctor]
    patients: list[Patient]
    slots: list[Slot]

    def counts(self):
        return {
            "divisions": len({item.division for item in self.localities}),
            "districts": len({item.district for item in self.localities}),
            "localities": len(self.localities),
            "facilities": len(self.facilities),
            "doctors": len(self.doctors),
            "patients": len(self.patients),
            "future_slots": dict(sorted(Counter(slot.surface for slot in self.slots).items())),
            "portal_login_accounts": 4,
            "historical_portal_visits": 2,
        }


def seed_id(kind: str, key: int | str) -> UUID:
    return uuid5(NAMESPACE, f"{kind}:{key}")


def seed_email(role: str, number: int) -> str:
    return f"{role}-{number:04d}@{EMAIL_DOMAIN}"


def name_parts(rng: Random) -> tuple[str, str]:
    given, family = rng.choices(
        ((GIVEN_NAMES, FAMILY_NAMES), (OTHER_GIVEN_NAMES, OTHER_FAMILY_NAMES)), weights=(8, 2)
    )[0]
    return rng.choice(given), rng.choice(family)


def make_plan(settings: Settings) -> Plan:
    fixture = json.loads(GEOGRAPHY.read_text(encoding="utf-8"))
    districts = fixture["districts"]
    areas = [
        Locality(row["division"], row["district"], row["upazilas"][index])
        for index in range(max(len(row["upazilas"]) for row in districts))
        for row in districts if index < len(row["upazilas"])
    ]
    district_count = len(districts)
    if fixture["version"] != 1 or len({area.district for area in areas}) != 64 or len(
        {area.division for area in areas}
    ) != 8 or len(set(areas)) != len(areas):
        raise ValueError("The Bangladesh geography fixture is incomplete or contains duplicates.")
    if not district_count <= settings.localities <= len(areas):
        raise ValueError(f"Locality count must be between {district_count} and {len(areas)}.")
    if not district_count <= settings.facilities <= settings.doctors:
        raise ValueError("Use at least 64 facilities and at least as many doctors as facilities.")
    if settings.doctors < district_count * len(SPECIALTIES) + settings.facilities - district_count:
        raise ValueError("Use enough doctors to staff every facility and cover all three specialties in each district.")
    if settings.patients < 2:
        raise ValueError("Use at least two patients for the portal scenarios.")
    if not 1 <= settings.horizon_days <= 365 or not (
        2 * settings.doctors <= settings.slots <= 2 * settings.doctors * settings.horizon_days
    ):
        raise ValueError("Use a 1–365 day horizon and 2 slots per doctor up to 2 per doctor per day.")
    if not date(2020, 1, 1) <= settings.as_of <= date(2099, 12, 31):
        raise ValueError("The reference date must be in 2020–2099.")

    localities = areas[:settings.localities]
    hubs = [area for area in localities if area.district == area.division]
    supply_rng = Random(f"{settings.seed}:facilities")
    facilities = []
    for index in range(settings.facilities):
        area = localities[index] if index < len(localities) else supply_rng.choice(hubs)
        kind, description = supply_rng.choices(FACILITY_TYPES, weights=(6, 2, 2))[0]
        name = f"{LABEL} {supply_rng.choice(FACILITY_ROOTS)} {description} BD-{index + 1:04d}"
        facilities.append(Facility(seed_id("facility", index + 1), area, name, kind))

    staffing = [
        (facility, specialty)
        for specialty in range(len(SPECIALTIES))
        for facility in facilities[:district_count]
    ]
    doctor_rng = Random(f"{settings.seed}:doctors")
    staffing.extend(
        (facility, doctor_rng.choices(range(len(SPECIALTIES)), weights=(6, 2, 2))[0])
        for facility in facilities[district_count:]
    )
    while len(staffing) < settings.doctors:
        facility = facilities[(len(staffing) - settings.facilities) % len(facilities)]
        specialty = doctor_rng.choices(range(len(SPECIALTIES)), weights=(6, 2, 2))[0]
        staffing.append((facility, specialty))

    doctors = []
    for number, (facility, specialty) in enumerate(staffing, 1):
        first, last = name_parts(doctor_rng)
        name = f"{LABEL} Dr. {first} {last} BD-{number:04d}"
        doctors.append(Doctor(seed_id("doctor", number), number, name, first[0] + last[0], facility, specialty))

    patient_rng = Random(f"{settings.seed}:patients")
    patients = []
    for number in range(1, settings.patients + 1):
        first, last = name_parts(patient_rng)
        area = localities[(number - 1) % len(localities)]
        patients.append(Patient(number, f"{LABEL} {first} {last} BD-{number:04d}", area.district,
                                patient_rng.randint(1945, 2007), patient_rng.choices(("bn", "en"), (9, 1))[0]))

    slots = []
    for index in range(settings.slots):
        round_index, doctor_index = divmod(index, len(doctors))
        doctor = doctors[doctor_index]
        # The first two passes give every doctor one slot on each surface tomorrow.
        surface_index = (round_index + doctor.number) % 2
        surface = ("demo", "core")[surface_index]
        day_index = round_index // 2
        days = 1 if day_index == 0 else 2 + (day_index - 1 + doctor.number) % (settings.horizon_days - 1)
        day = settings.as_of + timedelta(days=days)
        # Fixed, separate time bands keep overlapping date windows safely reusable.
        start = datetime.combine(day, time(9 + 6 * surface_index + doctor.number % 4, 30 * (doctor.number % 2)), DHAKA)
        slots.append(Slot(seed_id(f"{surface}-slot", f"{doctor.id}:{start.isoformat()}"), doctor, surface, start))

    return Plan(localities, facilities, doctors, patients, slots)


def platform_table(name, *columns):
    return table(name, *(column(name) for name in columns), schema="aurore")


LOCALITIES = platform_table("localities", "locality_id", "division", "district", "area_name")
FACILITIES = platform_table("facilities", "facility_id", "name", "facility_type", "locality_id",
                            "address", "is_demo", "is_listed")
SERVICE_CATALOG = platform_table("services", "service_id", "name_en", "name_bn")
FACILITY_SERVICES = platform_table("facility_services", "facility_id", "service_id")


def insert_missing(db, target, rows, counts, *, key=None, mutable=()):
    """Insert absent rows and verify the identity of every existing match."""
    key = key or tuple(col.name for col in target.primary_key)
    key_columns = [target.c[name] for name in key]
    label = f"{target.schema or 'public'}.{target.name}"
    for offset in range(0, len(rows), 500):
        batch = rows[offset:offset + 500]
        keys = [tuple(row[name] for name in key) for row in batch]
        if len(set(keys)) != len(keys):
            raise ValueError(f"Duplicate generated keys in {label}.")
        predicate = (key_columns[0].in_([value[0] for value in keys]) if len(key) == 1
                     else tuple_(*key_columns).in_(keys))
        existing = {
            tuple(row[name] for name in key): row
            for row in db.execute(select(target).where(predicate)).mappings()
        }
        pending = []
        for identity, row in zip(keys, batch, strict=True):
            current = existing.get(identity)
            if current is None:
                pending.append(row)
            elif any(current[name] != value for name, value in row.items() if name not in mutable):
                raise ValueError(f"Existing row in {label} conflicts with the generated identity.")
        if pending:
            db.execute(target.insert(), pending)
        counts[label] += len(pending)


def reference_specialties(db):
    fixture = json.loads(DEMO_FIXTURE.read_text(encoding="utf-8"))
    demo_ids = dict(db.execute(select(demo.Specialty.name, demo.Specialty.id)).tuples().all())
    core_ids = dict(db.execute(select(core.CoreSpecialty.name, core.CoreSpecialty.specialty_id)).tuples().all())
    known = {row["name"]: row["id"] for row in fixture["specialties"]}
    demo_categories = set(db.scalars(select(demo.CategorySpecialty.specialty_id)))
    core_categories = set(db.scalars(select(core.CoreCategorySpecialty.specialty_id)))
    if any(demo_ids.get(name) != known[name] or demo_ids[name] not in demo_categories
           or core_ids.get(name) not in core_categories for name in SPECIALTIES):
        raise ValueError("Baseline specialty and category mappings are required. Run the existing baseline seeder first.")
    return [demo_ids[name] for name in SPECIALTIES], [core_ids[name] for name in SPECIALTIES]


def write_platform_directory(db, plan, counts):
    geography = [
        {"division": area.division, "district": area.district, "area_name": area.area}
        for area in plan.localities
    ]
    locality_key = ("division", "district", "area_name")
    insert_missing(db, LOCALITIES, geography, counts, key=locality_key)
    locality_ids = {
        (row.division, row.district, row.area_name): row.locality_id
        for row in db.execute(select(LOCALITIES))
    }
    insert_missing(db, FACILITIES, [
        {"facility_id": item.id, "name": item.name, "facility_type": item.kind,
         "locality_id": locality_ids[(item.locality.division, item.locality.district, item.locality.area)],
         "address": f"Fictional site, {item.locality.area}, {item.locality.district}",
         "is_demo": True, "is_listed": True}
        for item in plan.facilities
    ], counts, key=("facility_id",), mutable=("is_listed",))
    insert_missing(db, SERVICE_CATALOG, [
        {"name_en": english, "name_bn": bengali} for english, bengali in SERVICES
    ], counts, key=("name_en",))
    service_ids = dict(db.execute(select(SERVICE_CATALOG.c.name_en, SERVICE_CATALOG.c.service_id)).tuples().all())
    links = sorted({(doctor.facility.id, service_ids[SERVICES[doctor.specialty][0]]) for doctor in plan.doctors})
    insert_missing(db, FACILITY_SERVICES, [
        {"facility_id": facility_id, "service_id": service_id} for facility_id, service_id in links
    ], counts, key=("facility_id", "service_id"))


def write_people_and_facilities(db, plan, password, counts, demo_specialties, core_specialties):
    password_hash = hash_password(password)
    accounts = [
        {"user_id": seed_id(f"{role}-account", number), "email": seed_email(role, number),
         "password_hash": password_hash if number <= 2 else "!",
         "role_code": role, "status": "active" if number <= 2 else "suspended", "created_at": HISTORY_START}
        for role, numbers in (("patient", [p.number for p in plan.patients]), ("doctor", [d.number for d in plan.doctors]))
        for number in numbers
    ]
    insert_missing(db, core.UserAccount.__table__, accounts, counts, mutable=("password_hash", "status"))
    insert_missing(db, core.PatientProfile.__table__, [
        {"patient_id": seed_id("patient", p.number), "user_id": seed_id("patient-account", p.number),
         "full_name": p.name, "birth_year": p.birth_year, "district": p.district, "preferred_language": p.language}
        for p in plan.patients
    ], counts)
    insert_missing(db, demo.Facility.__table__, [
        {"id": str(f.id), "name": f.name, "district": f.locality.district} for f in plan.facilities
    ], counts)
    insert_missing(db, core.CoreFacility.__table__, [
        {"facility_id": f.id, "name": f.name, "district": f.locality.district, "refreshed_at": HISTORY_START}
        for f in plan.facilities
    ], counts, mutable=("refreshed_at",))
    insert_missing(db, demo.Doctor.__table__, [
        {"id": str(d.id), "name": d.name, "initials": d.initials, "facility_id": str(d.facility.id)}
        for d in plan.doctors
    ], counts)
    insert_missing(db, core.DoctorProfile.__table__, [
        {"doctor_id": d.id, "user_id": seed_id("doctor-account", d.number), "full_name": d.name,
         "initials": d.initials, "registration_no": f"AURORE-SYNTH-BD-{d.number:04d}", "verified": True}
        for d in plan.doctors
    ], counts, mutable=("verified",))
    insert_missing(db, demo.DoctorSpecialty.__table__, [
        {"doctor_id": str(d.id), "specialty_id": demo_specialties[d.specialty], "role": "primary"}
        for d in plan.doctors
    ], counts)
    insert_missing(db, core.CoreDoctorSpecialty.__table__, [
        {"doctor_id": d.id, "specialty_id": core_specialties[d.specialty], "role": "primary"}
        for d in plan.doctors
    ], counts)


def check_slot_windows(db, plan, slots):
    windows = defaultdict(dict)
    for slot in slots:
        windows[slot.doctor.id][(slot.surface, str(slot.id))] = (slot.start, slot.start + SLOT_LENGTH)
    for row in db.execute(select(demo.AvailableSlot).where(
        demo.AvailableSlot.doctor_id.in_([str(d.id) for d in plan.doctors])
    )).scalars():
        # Demo has no end time. Use the generator's half-hour convention.
        windows[UUID(row.doctor_id)][("demo", row.id)] = (row.starts_at, row.starts_at + SLOT_LENGTH)
    for row in db.execute(select(core.AvailabilitySlot).where(
        core.AvailabilitySlot.doctor_id.in_([d.id for d in plan.doctors])
    )).scalars():
        windows[row.doctor_id][("core", str(row.slot_id))] = (row.starts_at, row.ends_at)
    for by_id in windows.values():
        ranges = sorted(by_id.values())
        if any(left[1] > right[0] for left, right in zip(ranges, ranges[1:])):
            raise ValueError("Generated or existing time windows overlap for a synthetic doctor.")


def write_slots_and_scenarios(db, plan, counts):
    historical = [
        Slot(seed_id("historical-slot", doctor.number), doctor, "core", HISTORY_START + timedelta(hours=doctor.number))
        for doctor in plan.doctors[:2]
    ]
    check_slot_windows(db, plan, [*plan.slots, *historical])
    demo_rows = [
        {"id": str(s.id), "doctor_id": str(s.doctor.id), "starts_at": s.start, "status": "available"}
        for s in plan.slots if s.surface == "demo"
    ]
    core_rows = [
        {"slot_id": s.id, "doctor_id": s.doctor.id, "facility_id": s.doctor.facility.id,
         "starts_at": s.start, "ends_at": s.start + SLOT_LENGTH, "slot_status": "available"}
        for s in plan.slots if s.surface == "core"
    ]
    core_rows.extend(
        {"slot_id": s.id, "doctor_id": s.doctor.id, "facility_id": s.doctor.facility.id,
         "starts_at": s.start, "ends_at": s.start + SLOT_LENGTH, "slot_status": "unavailable"}
        for s in historical
    )
    insert_missing(db, demo.AvailableSlot.__table__, demo_rows, counts, mutable=("status",))
    insert_missing(db, core.AvailabilitySlot.__table__, core_rows, counts, mutable=("slot_status",))

    for slot in historical:
        number = slot.doctor.number
        patient_id = seed_id("patient", number)
        appointment_id = seed_id("appointment", number)
        insert_missing(db, core.CoreAppointment.__table__, [
            {"appointment_id": appointment_id, "patient_id": patient_id, "slot_id": slot.id,
             "status": "completed", "booked_at": slot.start - timedelta(days=1)}
        ], counts, mutable=("status",))
        insert_missing(db, core.Consultation.__table__, [
            {"consultation_id": seed_id("consultation", number), "patient_id": patient_id,
             "doctor_id": slot.doctor.id, "appointment_id": appointment_id, "status": "finalized",
             "summary_note": "Synthetic demonstration visit. No clinical findings recorded.",
             "created_at": slot.start, "finalized_at": slot.start + SLOT_LENGTH}
        ], counts, mutable=("status", "summary_note", "finalized_at"))
        insert_missing(db, core.RecordAccessGrant.__table__, [
            {"grant_id": seed_id("grant", number), "patient_id": patient_id,
             "patient_user_id": seed_id("patient-account", number), "doctor_id": slot.doctor.id,
             "scope": "full_records", "granted_at": slot.start - timedelta(days=1)}
        ], counts, mutable=("scope",))


def write_dataset(db, plan, password):
    """Write the plan in the caller's transaction, after the CLI safety checks."""
    demo_specialties, core_specialties = reference_specialties(db)
    counts = Counter()
    write_people_and_facilities(db, plan, password, counts, demo_specialties, core_specialties)
    write_platform_directory(db, plan, counts)
    write_slots_and_scenarios(db, plan, counts)
    return dict(sorted(counts.items()))


def compose_destination(url):
    parsed = make_url(url)
    if (not Path("/.dockerenv").is_file() or parsed.drivername != "postgresql+psycopg"
            or parsed.host != "postgres" or parsed.port != 5432 or not parsed.database
            or parsed.query or os.getenv("PGHOSTADDR") or os.getenv("PGSERVICE")):
        raise ValueError("Apply requires the standard local Compose migrate service and its postgres:5432 URL.")
    address = ipaddress.IPv4Address(socket.gethostbyname("postgres"))
    if not any(address in ipaddress.IPv4Network(block) for block in
               ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise ValueError("Compose postgres must resolve to a private IPv4 address.")
    return parsed.update_query_dict({"hostaddr": str(address)}), str(address)


def verify_local_database(db, expected_address):
    # Read the stored database comment, not a session setting supplied by the caller.
    row = db.execute(text("""
        SELECT pg_catalog.shobj_description(d.oid, 'pg_database') AS marker,
               (:prefix || ':' || c.system_identifier || ':' || d.oid) AS expected_marker,
               pg_catalog.host(pg_catalog.inet_server_addr()) AS server_address
          FROM pg_catalog.pg_database d
          CROSS JOIN pg_catalog.pg_control_system() c
         WHERE d.datname = pg_catalog.current_database()
    """), {"prefix": MARKER}).one()
    if row.server_address != expected_address or row.marker != row.expected_marker:
        raise ValueError("The target is missing the local development marker for this PostgreSQL cluster and database.")
    if db.scalars(text("SELECT version_num FROM public.alembic_version")).all() != ["0007"]:
        raise ValueError("The local database must be at Alembic revision 0007.")


def apply(plan, password):
    if not password or not 12 <= len(password) <= 128:
        raise ValueError("Set AURORE_BD_PORTAL_PASSWORD to a demo-only password of 12–128 characters.")
    now = datetime.now(DHAKA)
    near_term = {(slot.doctor.id, slot.surface) for slot in plan.slots
                 if now < slot.start <= now + timedelta(days=3)}
    if len(near_term) != 2 * len(plan.doctors):
        raise ValueError("Every doctor needs a slot on both surfaces in the next three days. Use today's --as-of.")
    url, address = compose_destination(database_url())
    engine = make_engine(url)
    try:
        with Session(engine) as db, db.begin():
            verify_local_database(db, address)
            db.execute(text("SELECT pg_catalog.pg_advisory_xact_lock(hashtext(:label))"), {"label": MARKER})
            return write_dataset(db, plan, password)
    finally:
        engine.dispose()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--patients", type=int, default=1000)
    parser.add_argument("--localities", type=int, default=300)
    parser.add_argument("--facilities", type=int, default=320)
    parser.add_argument("--doctors", type=int, default=1600)
    parser.add_argument("--slots", type=int, default=12000, help="Total planned open slots across both booking surfaces.")
    parser.add_argument("--seed", type=int, default=2027)
    parser.add_argument("--as-of", type=date.fromisoformat, default=datetime.now(DHAKA).date())
    parser.add_argument("--horizon-days", type=int, default=21)
    parser.add_argument("--apply", action="store_true", help="Write to the explicitly marked local Compose database.")
    args = parser.parse_args(argv)
    settings = Settings(args.patients, args.localities, args.facilities, args.doctors, args.slots,
                        args.seed, args.as_of, args.horizon_days)
    try:
        plan = make_plan(settings)
        result = {"mode": "apply" if args.apply else "dry-run", "as_of_dhaka": args.as_of.isoformat(),
                  "seed": args.seed, "planned": plan.counts()}
        if args.apply:
            result["inserted"] = apply(plan, os.getenv("AURORE_BD_PORTAL_PASSWORD"))
    except (ValueError, RuntimeError) as exc:
        parser.exit(1, f"Bangladesh seed stopped. {exc}\n")
    except IntegrityError:
        parser.exit(1, "Bangladesh seed stopped. A database constraint rejected a row and the transaction rolled back.\n")
    except (OSError, SQLAlchemyError) as exc:
        # Connection and statement errors can contain credentials or password hashes.
        parser.exit(1, f"Bangladesh seed stopped. {type(exc).__name__} during database or fixture access.\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
