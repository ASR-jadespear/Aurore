from dataclasses import dataclass, field
import re
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models as m, schemas as s

UrgencyLevel = Literal["routine", "prompt", "urgent_escalation"]
UncertaintyLevel = Literal["low", "medium", "high"]

BENGALI_CHAR_RE = re.compile(r"[\u0980-\u09FF]")
LATIN_CHAR_RE = re.compile(r"[A-Za-z]")

BANGLISH_HINTS = {
    "amar", "amader", "ami", "betha", "byatha", "jor", "jwor", "chokh", "chokhe",
    "chulkani", "kashi", "sordi", "shordi", "shashkosto", "shash", "din", "dhore",
    "matha", "buk", "buke", "twok", "tok", "jhapsa", "choshma", "pet", "pete",
    "bomi", "lal", "fule", "ghuma", "onek", "khub", "hothat", "rokto", "bron",
}

DURATION_HINTS = (
    "day", "days", "week", "weeks", "month", "months", "hour", "hours", "today", "yesterday",
    "din", "soptaho", "mash", "ghonta", "ajke", "gotokal",
    "দিন", "সপ্তাহ", "মাস", "ঘণ্টা", "আজ", "গতকাল",
)

URGENT_ESCALATION_EN = (
    "Your description includes urgent warning signs. This prototype cannot provide medical diagnosis "
    "or emergency triage. Please seek immediate in-person emergency care (call 999 in Bangladesh or "
    "go to the nearest hospital emergency department)."
)

URGENT_ESCALATION_BN = (
    "আপনার বর্ণনায় জরুরি সতর্কতা লক্ষণ রয়েছে। এই প্রোটোটাইপ কোনো চিকিৎসা নির্ণয় বা জরুরি ট্রায়াজ "
    "দিতে পারে না। অনুগ্রহ করে অবিলম্বে নিকটস্থ হাসপাতালের জরুরি বিভাগে যান অথবা জরুরি সহায়তার জন্য "
    "৯৯৯-এ কল করুন।"
)


@dataclass(frozen=True)
class RedFlagRule:
    code: str
    label_en: str
    patterns: tuple[re.Pattern[str], ...]


@dataclass(frozen=True)
class RedFlagCheck:
    triggered: bool
    flags: list[str]
    labels_en: list[str]
    explanation_en: str = ""
    explanation_bn: str = ""


@dataclass(frozen=True)
class ConceptRule:
    concept: str
    category_id: str
    patterns: tuple[re.Pattern[str], ...]


@dataclass
class GroundedNavigation:
    detected_language: str
    extracted_symptoms: list[str]
    urgency_flag: UrgencyLevel
    red_flags_triggered: bool
    red_flags: list[str]
    uncertainty_level: UncertaintyLevel
    mapped_category_id: str
    clarifying_questions: list[s.ClarifyingQuestion] = field(default_factory=list)
    explanation_en: str = ""
    explanation_bn: str = ""
    fallback_used: bool = False
    fallback_reason: str | None = None
    llm_model: str | None = None


def _compile_patterns(*raw: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(pattern, re.IGNORECASE) for pattern in raw)


RED_FLAG_RULES: tuple[RedFlagRule, ...] = (
    RedFlagRule(
        code="chest_pain_or_pressure",
        label_en="Chest pain or pressure",
        patterns=_compile_patterns(
            r"\bchest(?:\s+\w+){0,2}\s+(pain|tightness|pressure|heaviness|crushing)\b",
            r"\bpain\s+in\s+(my\s+)?chest\b",
            r"\bbuk(e|er)?(?:\s+\w+){0,2}\s*(betha|byatha|chap|jontrona)\b",
            r"বুক(ে|ের)?(?:\s+\S+){0,2}\s*(ব্যথা|ব্যাথা|চাপ|যন্ত্রণা)",
        ),
    ),
    RedFlagRule(
        code="breathing_distress",
        label_en="Severe breathing difficulty",
        patterns=_compile_patterns(
            r"\b(can'?t|cannot|unable\s+to|hard\s+to|difficulty|trouble)\s+breath(e|ing)\b",
            r"\bshortness\s+of\s+breath\b",
            r"\b(choking|gasping|blue\s+lips)\b",
            r"\b(shash\s*kosto|shashkosto|shash\s+nite\s+kosto|nishash\s+nite\s+kosto)\b",
            r"(শ্বাসকষ্ট|শ্বাস\s*নিতে\s*কষ্ট|নিঃশ্বাস\s*নিতে\s*কষ্ট)",
        ),
    ),
    RedFlagRule(
        code="neuro_or_consciousness_warning",
        label_en="Sudden weakness, fainting, or seizure",
        patterns=_compile_patterns(
            r"\b(unconscious|fainted|fainting|passed\s+out|seizure|convulsion)\b",
            r"\b(slurred\s+speech|face\s+droop|sudden\s+paralysis|can'?t\s+move\s+(my\s+)?(arm|leg|side))\b",
            r"\b(oggyan|khichuni|mukh\s+beke|hat\s+pa\s+obosh)\b",
            r"(অজ্ঞান|খিঁচুনি|মুখ\s*বেঁকে|হাত[\s-]*পা\s*অবশ|প্যারালাইসিস)",
        ),
    ),
    RedFlagRule(
        code="severe_bleeding_or_trauma",
        label_en="Severe bleeding or coughing/vomiting blood",
        patterns=_compile_patterns(
            r"\b(heavy\s+bleeding|uncontrolled\s+bleeding|vomiting\s+blood|coughing\s+up?\s+blood)\b",
            r"\b(severe\s+head\s+injury|major\s+accident)\b",
            r"\b(rokto\s+bomi|kashir\s+sathe\s+rokto|prochur\s+roktopat)\b",
            r"(রক্ত\s*বমি|কাশির\s*সাথে\s*রক্ত|প্রচুর\s*রক্তপাত)",
        ),
    ),
    RedFlagRule(
        code="sudden_vision_loss_or_eye_trauma",
        label_en="Sudden vision loss or eye chemical/trauma injury",
        patterns=_compile_patterns(
            r"\b(sudden(ly)?\s+(blind|vision\s+loss|lost\s+vision)|cannot\s+see\s+suddenly)\b",
            r"\b(chemical|acid|bleach)\s+(in|splashed\s+in)\s+(my\s+)?eye\b",
            r"\b(hothat\s+chokhe\s+(dekhte\s+pachhi\s+na|dekha\s+bondho)|chokhe\s+acid)\b",
            r"(হঠাৎ\s*চোখে\s*(দেখা\s*বন্ধ|দেখতে\s*পাচ্ছি\s*না)|চোখে\s*এসিড)",
        ),
    ),
    RedFlagRule(
        code="severe_allergic_swelling",
        label_en="Throat or tongue swelling",
        patterns=_compile_patterns(
            r"\b(throat|tongue)\s+(swelling|swollen|closing)\b",
            r"\b(gola|jibha)\s+fule\b",
            r"(গলা\s*ফুলে|জিহ্বা\s*ফুলে)",
        ),
    ),
    RedFlagRule(
        code="self_harm_crisis",
        label_en="Immediate safety crisis",
        patterns=_compile_patterns(
            r"\b(suicid(al|e)|kill\s+myself|end\s+my\s+life|hurt\s+myself)\b",
            r"(আত্মহত্যা|নিজেকে\s*ক্ষতি)",
        ),
    ),
)


CONCEPT_RULES: tuple[ConceptRule, ...] = (
    # Eye care concepts
    ConceptRule("Blurry or changed vision", "eye", _compile_patterns(
        r"\b(blur(ry|red)?\s*(vision|sight|eye)?|double\s+vision|vision\s+(change|problem|check)|near\s*sighted|far\s*sighted)\b",
        r"\b(jhapsa|chokhe\s+kom\s+dekha)\b",
        r"(ঝাপসা|চোখে\s*কম\s*দেখ)",
    )),
    ConceptRule("Eyewear or screen eye strain", "eye", _compile_patterns(
        r"\b(glasses|spectacles|contact\s+lens(es)?|eyewear|eye\s+strain|screen\s+fatigue)\b",
        r"\b(choshma|chasma)\b",
        r"(চশমা|স্ক্রিন\s*ব্যবহারে\s*চোখ)",
    )),
    ConceptRule("Eye redness, dryness, or discomfort", "eye", _compile_patterns(
        r"\b(eye\s+(pain|ache|itch(y|ing)?|red(ness)?|dry(ness)?|burn(ing)?|watering|irritation|discomfort)|red\s+eye|dry\s+eyes?|itchy\s+eyes?|watery\s+eyes?)\b",
        r"\b(chokh(e|er)?\s*(betha|byatha|lal|chulkani|pani|jala|shukno)|chokh\b)",
        r"(চোখ(ে|ের)?\s*(ব্যথা|ব্যাথা|লাল|চুলকানি|পানি|জ্বালা|খসখস)|চোখ)",
    )),
    # Skin care concepts
    ConceptRule("Skin rash or bumps", "skin", _compile_patterns(
        r"\b(rash(es)?|hives|bumps|blister(s)?|spots|patches|red\s+patches)\b",
        r"\b(fuskuri|goti|lal\s+dag)\b",
        r"(র‍্যাশ|ফুসকুড়ি|লাল\s*দাগ|চাকা\s*চাকা)",
    )),
    ConceptRule("Skin itching or dryness", "skin", _compile_patterns(
        r"\b(itch(y|ing)?\s+skin|dry\s+skin|flaky\s+skin|skin\s+(irritation|allergy|peeling|redness)|eczema|dermatitis)\b",
        r"\b(chulkani|twok(e|er)?\s*(shukno|chulkani|somossa)|gaye\s+chulkani)\b",
        r"(চুলকানি|ত্বক(ে|ের)?\s*(শুষ্ক|চুলকানি|সমস্যা)|চর্ম)",
    )),
    ConceptRule("Acne, skin tone, or routine concern", "skin", _compile_patterns(
        r"\b(acne|pimple(s)?|breakout(s)?|skin\s+(texture|tone|routine|care)|dark\s+spots|dandruff|hair\s+fall)\b",
        r"\b(bron|brono|mukhe\s+dag|twok)\b",
        r"(ব্রণ|মুখে\s*দাগ|ত্বক)",
    )),
    # General consultation concepts
    ConceptRule("Fever or chills", "general", _compile_patterns(
        r"\b(fever(ish)?|high\s+temp(erature)?|chills)\b",
        r"\b(jor|jwor)\b",
        r"(জ্বর|শীত\s*লাগ)",
    )),
    ConceptRule("Headache or body ache", "general", _compile_patterns(
        r"\b(headache|migraine|body\s+ache|joint\s+pain|muscle\s+pain|fatigue|tired(ness)?|weak(ness)?)\b",
        r"\b(matha\s*(betha|byatha)|shorir\s*(betha|byatha)|durbol(ota)?)\b",
        r"(মাথা\s*(ব্যথা|ব্যাথা)|শরীর\s*(ব্যথা|ব্যাথা)|দুর্বল)",
    )),
    ConceptRule("Cough, cold, or sore throat", "general", _compile_patterns(
        r"\b(cough(ing)?|cold|runny\s+nose|sore\s+throat|sneezing|flu)\b",
        r"\b(kashi|sordi|shordi|gola\s*(betha|byatha))\b",
        r"(কাশি|সর্দি|গলা\s*(ব্যথা|ব্যাথা))",
    )),
    ConceptRule("Stomach discomfort or nausea", "general", _compile_patterns(
        r"\b(stomach\s*(ache|pain|upset)|abdominal\s+pain|nausea|vomit(ing)?|diarrhea|acidity|indigestion)\b",
        r"\b(pet(e)?\s*(betha|byatha|kharap)|bomi|gas|acidity)\b",
        r"(পেট(ে)?\s*(ব্যথা|ব্যাথা|খারাপ)|বমি|অ্যাসিডিটি)",
    )),
    ConceptRule("Routine wellness or general checkup", "general", _compile_patterns(
        r"\b(checkup|check-up|routine\s+visit|general\s+health|wellness|follow-?up)\b",
        r"(রুটিন\s*চেকআপ|সাধারণ\s*পরামর্শ|চেকআপ)",
    )),
)


CATEGORY_EXPLANATIONS: dict[str, tuple[str, str]] = {
    "eye": (
        "Based on your verified description, Eye care (Ophthalmology) is the closest mock navigation category "
        "for discussing vision, eyewear, or eye comfort. This is navigation support only, not a medical diagnosis.",
        "আপনার যাচাইকৃত বর্ণনা অনুযায়ী দৃষ্টি, চশমা বা চোখের আরাম নিয়ে আলোচনার জন্য চক্ষু যত্ন (Eye care) "
        "সবচেয়ে উপযুক্ত ডেমো বিভাগ। এটি শুধুমাত্র দিকনির্দেশনা, কোনো চিকিৎসা নির্ণয় নয়।",
    ),
    "skin": (
        "Based on your verified description, Skin care (Dermatology) is the closest mock navigation category "
        "for discussing skin changes, itching, rashes, or routines. This is navigation support only, not a medical diagnosis.",
        "আপনার যাচাইকৃত বর্ণনা অনুযায়ী ত্বকের পরিবর্তন, চুলকানি, র‍্যাশ বা যত্ন নিয়ে আলোচনার জন্য ত্বক যত্ন (Skin care) "
        "সবচেয়ে উপযুক্ত ডেমো বিভাগ। এটি শুধুমাত্র দিকনির্দেশনা, কোনো চিকিৎসা নির্ণয় নয়।",
    ),
    "general": (
        "Based on your verified description, General consultation (General medicine) is the safest mock navigation "
        "starting point for an overall evaluation. This is navigation support only, not a medical diagnosis.",
        "আপনার যাচাইকৃত বর্ণনা অনুযায়ী সার্বিক মূল্যায়নের জন্য সাধারণ পরামর্শ (General consultation) সবচেয়ে "
        "নিরাপদ ডেমো সূচনা বিভাগ। এটি শুধুমাত্র দিকনির্দেশনা, কোনো চিকিৎসা নির্ণয় নয়।",
    ),
}


DURATION_CLARIFYING_QUESTION = s.ClarifyingQuestion(
    id="symptom-duration",
    prompt_en="How long have you noticed this?",
    prompt_bn="আপনি কতদিন ধরে এটি অনুভব করছেন?",
    options=[
        s.ClarifyingQuestionOption(value="today", label_en="Started today (under 24 hours)", label_bn="আজ শুরু হয়েছে (২৪ ঘণ্টার কম)"),
        s.ClarifyingQuestionOption(value="few-days", label_en="A few days (2–7 days)", label_bn="কয়েক দিন ধরে (২–৭ দিন)"),
        s.ClarifyingQuestionOption(value="over-week", label_en="More than a week", label_bn="এক সপ্তাহের বেশি"),
        s.ClarifyingQuestionOption(value="unsure", label_en="Not sure", label_bn="নিশ্চিত নই"),
    ],
)

IMPACT_CLARIFYING_QUESTION = s.ClarifyingQuestion(
    id="symptom-severity",
    prompt_en="How much is it affecting daily activities right now?",
    prompt_bn="এটি বর্তমানে আপনার দৈনন্দিন কাজে কতটা প্রভাব ফেলছে?",
    options=[
        s.ClarifyingQuestionOption(value="mild", label_en="Mild — noticeable but manageable", label_bn="হালকা — বোঝা যায় তবে সামলানো যায়"),
        s.ClarifyingQuestionOption(value="moderate", label_en="Moderate — disruptive to daily routine", label_bn="মাঝারি — দৈনন্দিন কাজে ব্যাঘাত ঘটছে"),
        s.ClarifyingQuestionOption(value="worsening", label_en="Getting worse quickly", label_bn="দ্রুত বাড়ছে"),
        s.ClarifyingQuestionOption(value="routine-check", label_en="Mostly a routine question", label_bn="মূলত সাধারণ জানার জন্য"),
    ],
)

AREA_CLARIFYING_QUESTION = s.ClarifyingQuestion(
    id="primary-focus-area",
    prompt_en="Which area feels like the main priority for this visit?",
    prompt_bn="এই ভিজিটের জন্য কোন বিষয়টি সবচেয়ে গুরুত্বপূর্ণ মনে হচ্ছে?",
    options=[
        s.ClarifyingQuestionOption(value="eye", label_en="Eye comfort or vision", label_bn="চোখের আরাম বা দৃষ্টি"),
        s.ClarifyingQuestionOption(value="skin", label_en="Skin appearance or itching", label_bn="ত্বকের পরিবর্তন বা চুলকানি"),
        s.ClarifyingQuestionOption(value="general", label_en="General health / multiple symptoms", label_bn="সাধারণ স্বাস্থ্য / একাধিক লক্ষণ"),
    ],
)


def detect_language(text: str) -> Literal["en", "bn", "mixed"]:
    has_bn = bool(BENGALI_CHAR_RE.search(text))
    has_latin = bool(LATIN_CHAR_RE.search(text))
    if has_bn and has_latin:
        return "mixed"
    if has_bn:
        return "bn"
    tokens = set(re.findall(r"[a-z]+", text.lower()))
    if tokens & BANGLISH_HINTS:
        return "mixed"
    return "en"


def _lexicon_matches(db: Session | None, text: str, *, red_flags_only: bool = False) -> list[m.SymptomLexicon]:
    if db is None:
        return []
    cleaned = " ".join(text.lower().split())
    if len(cleaned) < 4:
        return []
    # PostgreSQL pg_trgm word_similarity: keep red-flag threshold strict (0.72) so shared
    # suffixes like "matha betha" (0.60 vs "buke betha") never false-escalate.
    threshold = 0.72 if red_flags_only else 0.65
    similarity_expr = func.word_similarity(m.SymptomLexicon.alias_text, cleaned)
    stmt = (
        select(m.SymptomLexicon)
        .where(similarity_expr >= threshold)
        .order_by(similarity_expr.desc(), m.SymptomLexicon.id)
        .limit(8)
    )
    if red_flags_only:
        stmt = stmt.where(m.SymptomLexicon.is_red_flag.is_(True))
    return list(db.scalars(stmt).all())


def detect_red_flags(text: str, db: Session | None = None) -> RedFlagCheck:
    flags: list[str] = []
    labels: list[str] = []
    for rule in RED_FLAG_RULES:
        if any(pattern.search(text) for pattern in rule.patterns):
            if rule.code not in flags:
                flags.append(rule.code)
                labels.append(rule.label_en)
    for row in _lexicon_matches(db, text, red_flags_only=True):
        if row.red_flag_code and row.red_flag_code not in flags:
            flags.append(row.red_flag_code)
            labels.append(row.red_flag_label or row.concept)
    if flags:
        return RedFlagCheck(
            triggered=True,
            flags=flags,
            labels_en=labels,
            explanation_en=URGENT_ESCALATION_EN,
            explanation_bn=URGENT_ESCALATION_BN,
        )
    return RedFlagCheck(triggered=False, flags=[], labels_en=[])


def combine_intake_text(transcript: str, clarifying_answers: list[s.IntakeClarifyingAnswer]) -> str:
    if not clarifying_answers:
        return transcript.strip()
    extras = " ".join(f"{item.question_label}: {item.answer_label}" for item in clarifying_answers)
    return f"{transcript.strip()} {extras}".strip()


def _fallback_category(allowed_categories: dict[str, str]) -> str:
    if "general" in allowed_categories:
        return "general"
    return next(iter(allowed_categories))


def _default_explanations(category_id: str, allowed_categories: dict[str, str]) -> tuple[str, str]:
    if category_id in CATEGORY_EXPLANATIONS:
        return CATEGORY_EXPLANATIONS[category_id]
    label = allowed_categories.get(category_id, "General consultation")
    return (
        f"Based on your verified description, {label} is the closest mock navigation category. "
        "This is navigation support only, not a medical diagnosis.",
        f"আপনার যাচাইকৃত বর্ণনা অনুযায়ী {label} সবচেয়ে উপযুক্ত ডেমো বিভাগ। এটি শুধুমাত্র দিকনির্দেশনা, কোনো চিকিৎসা নির্ণয় নয়।",
    )


def deterministic_symptom_analyze(
    transcript: str,
    clarifying_answers: list[s.IntakeClarifyingAnswer],
    allowed_categories: dict[str, str],
    *,
    db: Session | None = None,
    finalize: bool = False,
    fallback_reason: str = "deterministic_mode",
    fallback_used: bool = True,
) -> GroundedNavigation:
    combined = combine_intake_text(transcript, clarifying_answers)
    detected_lang = detect_language(transcript)
    red_flags = detect_red_flags(combined, db=db)
    default_cat = _fallback_category(allowed_categories)

    if red_flags.triggered:
        return GroundedNavigation(
            detected_language=detected_lang,
            extracted_symptoms=red_flags.labels_en,
            urgency_flag="urgent_escalation",
            red_flags_triggered=True,
            red_flags=red_flags.flags,
            uncertainty_level="low",
            mapped_category_id=default_cat,
            clarifying_questions=[],
            explanation_en=red_flags.explanation_en,
            explanation_bn=red_flags.explanation_bn,
            fallback_used=False,
            fallback_reason=None,
            llm_model="deterministic-safety-gate",
        )

    matched_symptoms: list[str] = []
    category_hits: dict[str, int] = {}
    for rule in CONCEPT_RULES:
        if rule.category_id not in allowed_categories:
            continue
        if any(pattern.search(combined) for pattern in rule.patterns):
            matched_symptoms.append(rule.concept)
            category_hits[rule.category_id] = category_hits.get(rule.category_id, 0) + 1

    for row in _lexicon_matches(db, combined, red_flags_only=False):
        if row.is_red_flag or row.category_id not in allowed_categories:
            continue
        if row.concept not in matched_symptoms:
            matched_symptoms.append(row.concept)
        category_hits[row.category_id] = category_hits.get(row.category_id, 0) + 1

    # Honor explicit focus clarifying choice when user selected one.
    for answer in clarifying_answers:
        if answer.question_id == "primary-focus-area" and answer.answer_value in allowed_categories:
            category_hits[answer.answer_value] = category_hits.get(answer.answer_value, 0) + 3

    ranked = sorted(category_hits.items(), key=lambda pair: (-pair[1], pair[0]))
    if not ranked:
        chosen_category = default_cat
        uncertainty: UncertaintyLevel = "high"
    elif len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        chosen_category = default_cat
        uncertainty = "high"
    else:
        chosen_category = ranked[0][0]
        uncertainty = "low" if ranked[0][1] >= 2 or bool(clarifying_answers) else "medium"

    urgency: UrgencyLevel = "routine"
    lowered = combined.lower()
    if any(item.answer_value == "worsening" for item in clarifying_answers) or any(
        token in lowered for token in ("worsening", "severe", "high fever", "intense", "তীব্র", "বেশি জ্বর")
    ):
        urgency = "prompt"

    clarifying: list[s.ClarifyingQuestion] = []
    if not finalize and not clarifying_answers:
        has_duration = any(hint in lowered for hint in DURATION_HINTS)
        if uncertainty == "high":
            clarifying.append(AREA_CLARIFYING_QUESTION)
        if not has_duration:
            clarifying.append(DURATION_CLARIFYING_QUESTION)
        if len(clarifying) < 2:
            clarifying.append(IMPACT_CLARIFYING_QUESTION)

    exp_en, exp_bn = _default_explanations(chosen_category, allowed_categories)
    if uncertainty == "high" and not matched_symptoms:
        exp_en = (
            "Your description did not match a single narrow category, so General consultation is suggested "
            "as a safe starting point for non-diagnostic care navigation."
        )
        exp_bn = (
            "আপনার বর্ণনা কোনো একটি নির্দিষ্ট বিভাগের সাথে পুরোপুরি মেলেনি, তাই নিরাপদ সূচনা হিসেবে "
            "সাধারণ পরামর্শ (General consultation) প্রস্তাব করা হয়েছে।"
        )

    return GroundedNavigation(
        detected_language=detected_lang,
        extracted_symptoms=matched_symptoms or ["General symptom description recorded"],
        urgency_flag=urgency,
        red_flags_triggered=False,
        red_flags=[],
        uncertainty_level=uncertainty,
        mapped_category_id=chosen_category,
        clarifying_questions=clarifying[:3],
        explanation_en=exp_en,
        explanation_bn=exp_bn,
        fallback_used=fallback_used,
        fallback_reason=fallback_reason if fallback_used else None,
        llm_model="deterministic-fallback",
    )


def validate_and_ground_navigation(
    *,
    transcript: str,
    clarifying_answers: list[s.IntakeClarifyingAnswer],
    allowed_categories: dict[str, str],
    candidate_category_id: str | None,
    detected_symptoms: list[str],
    urgency_flag: UrgencyLevel,
    red_flags_detected: list[str],
    uncertainty_level: UncertaintyLevel,
    clarifying_questions: list[s.ClarifyingQuestion],
    explanation_en: str,
    explanation_bn: str,
    llm_model: str,
    finalize: bool,
    db: Session | None = None,
) -> GroundedNavigation:
    """Post-MedGemma deterministic safety & PostgreSQL category grounding gate."""
    combined = combine_intake_text(transcript, clarifying_answers)
    detected_lang = detect_language(transcript)
    default_cat = _fallback_category(allowed_categories)
    pre_flags = detect_red_flags(combined, db=db)

    all_flags = list(dict.fromkeys([*pre_flags.flags, *[flag.strip() for flag in red_flags_detected if flag.strip()]]))
    if pre_flags.triggered or urgency_flag == "urgent_escalation" or bool(all_flags):
        return GroundedNavigation(
            detected_language=detected_lang,
            extracted_symptoms=list(dict.fromkeys([*pre_flags.labels_en, *detected_symptoms]))[:8] or ["Urgent warning signs"],
            urgency_flag="urgent_escalation",
            red_flags_triggered=True,
            red_flags=all_flags or ["urgent_escalation"],
            uncertainty_level="low",
            mapped_category_id=default_cat,
            clarifying_questions=[],
            explanation_en=URGENT_ESCALATION_EN,
            explanation_bn=URGENT_ESCALATION_BN,
            fallback_used=False,
            fallback_reason=None,
            llm_model=llm_model,
        )

    fallback_used = False
    fallback_reason: str | None = None
    mapped_category = candidate_category_id if candidate_category_id in allowed_categories else None

    if mapped_category is None:
        mapped_category = default_cat
        fallback_used = True
        fallback_reason = "ungrounded_category_fallback"
        uncertainty_level = "high"
    elif uncertainty_level == "high" and mapped_category != default_cat:
        mapped_category = default_cat
        fallback_used = True
        fallback_reason = "high_uncertainty_gp_escalation"

    default_en, default_bn = _default_explanations(mapped_category, allowed_categories)
    clean_en = explanation_en.strip() or default_en
    clean_bn = explanation_bn.strip() or default_bn
    if "not a medical diagnosis" not in clean_en.lower() and "non-diagnostic" not in clean_en.lower():
        clean_en = f"{clean_en} (Non-diagnostic care navigation only.)"
    if "নির্ণয় নয়" not in clean_bn and "দিকনির্দেশনা" not in clean_bn:
        clean_bn = f"{clean_bn} (এটি শুধুমাত্র দিকনির্দেশনা, কোনো চিকিৎসা নির্ণয় নয়।)"

    safe_questions: list[s.ClarifyingQuestion] = []
    if not finalize and not clarifying_answers:
        for question in clarifying_questions[:3]:
            if question.options:
                safe_questions.append(question)

    cleaned_symptoms = [item.strip() for item in detected_symptoms if item.strip()][:8]
    if not cleaned_symptoms:
        cleaned_symptoms = ["Symptom summary verified"]

    return GroundedNavigation(
        detected_language=detected_lang,
        extracted_symptoms=cleaned_symptoms,
        urgency_flag=urgency_flag,
        red_flags_triggered=False,
        red_flags=[],
        uncertainty_level=uncertainty_level,
        mapped_category_id=mapped_category,
        clarifying_questions=safe_questions,
        explanation_en=clean_en,
        explanation_bn=clean_bn,
        fallback_used=fallback_used,
        fallback_reason=fallback_reason,
        llm_model=llm_model,
    )
