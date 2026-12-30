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
    "daat", "daad", "nei", "nai", "kintu", "khali", "shudhu", "hapani", "ghora",
}

DURATION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(today|tonight|this\s+morning|few\s+hours?|ajke|ঘণ্টা|আজ)\b", re.I), "< 24 hours / acute onset"),
    (re.compile(r"\b([2-7]\s*days?|few\s+days?|couple\s+of\s+days?|gotokal|yesterday|[2-7]\s*din|দিন)\b", re.I), "2–7 days"),
    (re.compile(r"\b(weeks?|soptaho|সপ্তাহ|more\s+than\s+a\s+week)\b", re.I), "1+ weeks"),
    (re.compile(r"\b(months?|years?|chronic|mash|bochor|মাস|বছর)\b", re.I), "Long-standing (weeks/months)"),
)

PROGRESSION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(worsening|getting\s+worse|spreading\s+fast|severe|intense|বাড়ছে|বাড়ছে|তীব্র)\b", re.I), "Worsening / intense"),
    (re.compile(r"\b(sudden|suddenly|abrupt|hothat|হঠাৎ)\b", re.I), "Sudden onset"),
    (re.compile(r"\b(gradual|slowly|intermittent|on\s+and\s+off|মাঝে\s+মাঝে)\b", re.I), "Gradual / intermittent"),
    (re.compile(r"\b(mild|manageable|slight|minor|হালকা)\b", re.I), "Mild / manageable"),
)

CONTEXT_TAG_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(screen|laptop|computer|phone|monitor|reading|স্ক্রিন|মোবাইল)\b", re.I), "Screen / near-work strain"),
    (re.compile(r"\b(contact\s+lens(es)?|ল্যান্স|লেন্স)\b", re.I), "Contact lens use"),
    (re.compile(r"\b(soap|cream|lotion|detergent|cosmetic|food|allergy|সাবান|ক্রিম|এলার্জি)\b", re.I), "Possible product/allergen trigger"),
    (re.compile(r"\b(after\s+eat(ing)?|meal|spicy|empty\s+stomach|খাওয়ার)\b", re.I), "Meal-related"),
    (re.compile(r"\b(night|morning|waking|সকালে|রাতে)\b", re.I), "Time-of-day pattern"),
    (re.compile(r"\b(pregnant|pregnancy|গর্ভবতী|গর্ভাবস্থ)\b", re.I), "Pregnancy context"),
    (re.compile(r"\b(baby|infant|newborn|toddler|শিশু|বাচ্চা|নবজাতক)\b", re.I), "Pediatric context"),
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

CRISIS_ESCALATION_EN = (
    "You matter, and immediate human support is available. If you feel unsafe or are thinking about hurting yourself, "
    "please call 999 (Bangladesh emergency services) or Kaan Pete Roi emotional support helpline at 09612-119911 "
    "right away, reach out to a trusted person nearby, or visit the nearest hospital emergency department."
)

CRISIS_ESCALATION_BN = (
    "আপনার জীবন মূল্যবান এবং এই মুহূর্তে জরুরি মানবিক সহায়তা পাওয়া সম্ভব। আপনি যদি নিজেকে ক্ষতি করার "
    "কথা ভাবেন বা অনিরাপদ বোধ করেন, অনুগ্রহ করে এখনই ৯৯৯ (জরুরি সেবা) অথবা কান পেতে রই হেল্পলাইনে "
    "(০৯৬১২-১১৯৯১১) কল করুন, কাছের বিশ্বস্ত কারো সাথে কথা বলুন, অথবা নিকটস্থ হাসপাতালের জরুরি বিভাগে যান।"
)

# Clause/negation splitters preserving inability emergencies ("cannot breathe", "not just chest pain").
CLAUSE_SPLIT_RE = re.compile(r"[,;.\n!]+|\b(?:but|however|except|though|kintu|tobe)\b|(?:\s+(?:কিন্তু|তবে)\s+)", re.I)
EN_NEGATION_RE = re.compile(
    r"\b(?:no|not(?!\s+(?:only|just|merely)\b)|without|denies|denied|never|absence\s+of|free\s+of|"
    r"do\s+not\s+have|don'?t\s+have|does\s+not\s+have|doesn'?t\s+have|did\s+not\s+have|didn'?t\s+have|"
    r"have\s+not\s+had|haven'?t\s+had|negative\s+for|ruled\s+out)\s+(?P<span_text>.+)",
    re.I,
)
BN_NEGATION_RE = re.compile(
    r"(?P<span_text>.+?)\s+(?:nei|nai|chara|hoyni|hocche\s+na|korche\s+na|na|নেই|নাই|ছাড়া|হয়নি|হচ্ছে\s*না|করছে\s*না|নয়)\b(?:\s+|$)",
    re.I,
)

# Output safety sanitizer: blocks autonomous prescribing/dosing or definitive disease diagnosis from LLM output.
UNSAFE_LLM_PRESCRIPTION_RE = re.compile(
    r"(?:\b\d+(?:\.\d+)?\s*(?:mg|ml|mcg|iu|tablets?|capsules?|drops)\b|"
    r"\b(?:prescribe|take|start\s+taking|stop\s+taking)\s+(?:[a-z]+\s+){0,2}(?:antibiotic|steroid|paracetamol|azithromycin|omeprazole|napa|seclo|medication|medicine|pills?)\b)",
    re.I,
)
UNSAFE_LLM_DIAGNOSIS_RE = re.compile(
    r"\b(?:you\s+(?:definitely\s+|likely\s+)?have|diagnosed\s+with|diagnosis\s+is|suffering\s+from|confirmed\s+case\s+of)\s+"
    r"(?:dengue|malaria|pneumonia|diabetes|cancer|glaucoma|eczema|migraine|typhoid|covid|asthma|appendicitis|infection|stroke)\b",
    re.I,
)


@dataclass(frozen=True)
class RedFlagRule:
    code: str
    label_en: str
    patterns: tuple[re.Pattern[str], ...]


@dataclass(frozen=True)
class CompoundRedFlagRule:
    code: str
    label_en: str
    group_a: tuple[re.Pattern[str], ...]
    group_b: tuple[re.Pattern[str], ...]


@dataclass(frozen=True)
class RedFlagCheck:
    triggered: bool
    flags: list[str]
    labels_en: list[str]
    explanation_en: str = ""
    explanation_bn: str = ""
    is_crisis: bool = False


@dataclass(frozen=True)
class ConceptRule:
    concept: str
    category_id: str
    patterns: tuple[re.Pattern[str], ...]
    weight: int = 2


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
    reasoning: s.IntakeReasoningDetails | None = None


def _compile_patterns(*raw: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(pattern, re.IGNORECASE) for pattern in raw)


RED_FLAG_RULES: tuple[RedFlagRule, ...] = (
    RedFlagRule(
        code="self_harm_crisis",
        label_en="Immediate crisis / self-harm safety support",
        patterns=_compile_patterns(
            r"\b(suicid(al|e)|kill\s+myself|end\s+my\s+life|hurt\s+myself|want\s+to\s+die)\b",
            r"(আত্মহত্যা|নিজেকে\s*ক্ষতি|বাঁচতে\s*ইচ্ছা\s*করছে\s*না)",
        ),
    ),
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
        label_en="Sudden weakness, fainting, confusion, stiff neck, or seizure",
        patterns=_compile_patterns(
            r"\b(unconscious|fainted|fainting|passed\s+out|seizure|convulsion)\b",
            r"\b(slurred\s+speech|face\s+droop|sudden\s+paralysis|can'?t\s+move\s+(my\s+)?(arm|leg|side))\b",
            r"\b(thunderclap\s+headache|worst\s+headache\s+of\s+(my\s+)?life|confused|disoriented)\b",
            r"\b(oggyan|khichuni|mukh\s+beke|hat\s+pa\s+obosh)\b",
            r"(অজ্ঞান|খিঁচুনি|মুখ\s*বেঁকে|হাত[\s-]*পা\s*অবশ|প্যারালাইসিস|অসংলগ্ন\s*কথা)",
        ),
    ),
    RedFlagRule(
        code="severe_bleeding_or_trauma",
        label_en="Severe bleeding, hematemesis, or black stool",
        patterns=_compile_patterns(
            r"\b(heavy\s+bleeding|uncontrolled\s+bleeding|vomiting\s+blood|coughing\s+up?\s+blood|black\s+tarry\s+stool|melena)\b",
            r"\b(severe\s+head\s+injury|major\s+accident|poison(ed|ing)?|overdose)\b",
            r"\b(rokto\s+bomi|kashir\s+sathe\s+rokto|prochur\s+roktopat|kalo\s+paykhana)\b",
            r"(রক্ত\s*বমি|কাশির\s*সাথে\s*রক্ত|প্রচুর\s*রক্তপাত|কালো\s*পায়খানা)",
        ),
    ),
    RedFlagRule(
        code="sudden_vision_loss_or_eye_trauma",
        label_en="Sudden vision loss or eye chemical/trauma emergency",
        patterns=_compile_patterns(
            r"\b(sudden(ly)?\s+(blind|vision\s+loss|lost\s+vision)|cannot\s+see\s+suddenly)\b",
            r"\b(chemical|acid|bleach)\s+(in|splashed\s+in)\s+(my\s+)?eye\b",
            r"\b(penetrating\s+eye\s+injury|eye\s+trauma)\b",
            r"\b(hothat\s+chokhe\s+(dekhte\s+pachhi\s+na|dekha\s+bondho)|chokhe\s+(acid|aghat))\b",
            r"(হঠাৎ\s*চোখে\s*(দেখা\s*বন্ধ|দেখতে\s*পাচ্ছি\s*না)|চোখে\s*(এসিড|আঘাত))",
        ),
    ),
    RedFlagRule(
        code="severe_allergic_swelling",
        label_en="Anaphylaxis or airway/facial swelling",
        patterns=_compile_patterns(
            r"\b((?:throat|tongue|lips?|face)\s+(?:swelling|swollen|closing)|anaphylaxis)\b",
            r"\b(gola|jibha|thot|mukh)\s+fule\b",
            r"(গলা\s*ফুলে|জিহ্বা\s*ফুলে|ঠোঁট\s*ফুলে)",
        ),
    ),
    RedFlagRule(
        code="dehydration_unable_to_keep_fluids",
        label_en="Severe dehydration or inability to keep fluids down",
        patterns=_compile_patterns(
            r"\b(can'?t|cannot|unable\s+to)\s+keep\s+(water|fluids?|liquids?)\s+down\b",
            r"\b(no\s+urine\s+for\s+(?:12|24)\s+hours|severe\s+dehydration)\b",
            r"(পানি\s*ধরে\s*রাখতে\s*পারছে\s*না|তীব্র\s*পানিশূন্যতা)",
        ),
    ),
)

COMPOUND_RED_FLAG_RULES: tuple[CompoundRedFlagRule, ...] = (
    CompoundRedFlagRule(
        code="meningitis_or_sepsis_warning",
        label_en="Fever with stiff neck, confusion, or non-blanching rash",
        group_a=_compile_patterns(r"\b(fever|high\s+temp|jor|jwor)\b", r"জ্বর"),
        group_b=_compile_patterns(
            r"\b(stiff\s+neck|neck\s+stiffness|confusion|confused|purple\s+spots|non-?blanching)\b",
            r"(ঘাড়\s*শক্ত|ঘাড়\s*নাড়াতে\s*কষ্ট|বিভ্রান্ত)",
        ),
    ),
    CompoundRedFlagRule(
        code="dengue_or_hemorrhagic_warning",
        label_en="Fever with bleeding, severe abdominal pain, or persistent vomiting",
        group_a=_compile_patterns(r"\b(fever|high\s+temp|jor|jwor|dengue)\b", r"(জ্বর|ডেঙ্গু)"),
        group_b=_compile_patterns(
            r"\b(gum\s+bleeding|nose\s*bleed|severe\s+(?:stomach|abdominal)\s+pain|persistent\s+vomiting|can'?t\s+keep\s+fluids)\b",
            r"\b(marir?\s+rokto|nak\s+diye\s+rokto|tibr[oa]\s+pete\s+betha)\b",
            r"(মাড়ি\s*থেকে\s*রক্ত|নাক\s*দিয়ে\s*রক্ত|তীব্র\s*পেটে\s*ব্যথা|অনবরত\s*বমি)",
        ),
    ),
    CompoundRedFlagRule(
        code="obstetric_warning",
        label_en="Pregnancy warning signs (bleeding, severe pain, or vision changes)",
        group_a=_compile_patterns(r"\b(pregnant|pregnancy)\b", r"(গর্ভবতী|গর্ভাবস্থ)"),
        group_b=_compile_patterns(
            r"\b(bleeding|severe\s+pain|blur(ry|red)\s+vision|severe\s+headache|faint)\b",
            r"(রক্তপাত|তীব্র\s*ব্যথা|ঝাপসা\s*দেখা|তীব্র\s*মাথা\s*ব্যথা)",
        ),
    ),
    CompoundRedFlagRule(
        code="pediatric_danger_sign",
        label_en="Infant or young child danger signs",
        group_a=_compile_patterns(r"\b(newborn|infant|baby|\b[1-9]\s*(?:month|week|day)s?\s*old)\b", r"(নবজাতক|শিশু|বাচ্চা)"),
        group_b=_compile_patterns(
            r"\b(fever|lethargic|unresponsive|unable\s+to\s+(?:feed|drink)|sunken\s+eyes|seizure)\b",
            r"(জ্বর|খেতে\s*পারছে\s*না|নিস্তেজ)",
        ),
    ),
    CompoundRedFlagRule(
        code="acute_glaucoma_warning",
        label_en="Severe eye pain with nausea/vomiting or light haloes",
        group_a=_compile_patterns(r"\b(severe\s+eye\s+pain|throbbing\s+eye\s+pain)\b", r"(চোখে\s*তীব্র\s*ব্যথা|তীব্র\s*চোখের\s*ব্যথা)"),
        group_b=_compile_patterns(r"\b(nausea|vomit(ing)?|haloes?|blurry\s+vision)\b", r"(বমি|ঝাপসা|আলোর\s*বলয়)"),
    ),
)


CONCEPT_RULES: tuple[ConceptRule, ...] = (
    # Eye care concepts
    ConceptRule("Blurry vision or floaters", "eye", _compile_patterns(
        r"\b(blur(ry|red)?\s*(vision|sight|eye)?|double\s+vision|floaters?|vision\s+(change|problem|check)|near\s*sighted|far\s*sighted)\b",
        r"\b(jhapsa|chokhe\s+kom\s+dekha)\b",
        r"(ঝাপসা|চোখে\s*কম\s*দেখ)",
    ), weight=2),
    ConceptRule("Eyewear or screen eye strain", "eye", _compile_patterns(
        r"\b(glasses|spectacles|contact\s+lens(es)?|eyewear|eye\s+strain|screen\s+fatigue)\b",
        r"\b(choshma|chasma)\b",
        r"(চশমা|স্ক্রিন\s*ব্যবহারে\s*চোখ|ল্যান্স|লেন্স)",
    ), weight=2),
    ConceptRule("Eye redness, dryness, discharge, or discomfort", "eye", _compile_patterns(
        r"\b(?:eyes?|eyelids?)(?:\s+\w+){0,3}\s+(?:pain|hurts?|ache|itch(?:y|ing)?|red(?:ness)?|dry(?:ness)?|burn(?:ing)?|water(?:ing|y)|discharge|irritat(?:ed|ing|ion)|discomfort|uncomfortable|sore|swollen)\b",
        r"\b(?:pink\s+eye|conjunctivitis|red\s+eyes?|dry\s+eyes?|itchy\s+eyes?|watery\s+eyes?|sore\s+eyes?)\b",
        r"\b(chokh(e|er)?\s*(betha|byatha|lal|chulkani|pani|jala|shukno|otha)|chokh\b)",
        r"(চোখ(ে|ের)?\s*(ব্যথা|ব্যাথা|লাল|চুলকানি|পানি|জ্বালা|খসখস|ওঠা)|চোখ)",
    ), weight=2),
    ConceptRule("Eye light sensitivity or headache around eyes", "eye", _compile_patterns(
        r"\b(light\s+sensitiv(e|ity)|photophobia|haloes?\s+around\s+lights?|glare)\b",
        r"(আলো\s*সহ্য|চোখে\s*আলো)",
    ), weight=2),
    # Skin care concepts
    ConceptRule("Skin rash, hives, or fungal patches", "skin", _compile_patterns(
        r"\b(rash(es)?|hives|bumps|blister(s)?|spots|red\s+patches|ringworm|fungal|psoriasis)\b",
        r"\b(fuskuri|goti|lal\s+dag|daat|daad)\b",
        r"(র‍্যাশ|ফুসকুড়ি|লাল\s*দাগ|চাকা\s*চাকা|দাদ|আমবাত)",
    ), weight=2),
    ConceptRule("Skin itching, dryness, or allergy", "skin", _compile_patterns(
        r"\b(?:skin|scalp)(?:\s+\w+){0,3}\s+(?:itch(?:y|ing)?|dry(?:ness)?|flaky|irritat(?:ed|ing|ion)|allergy|peeling|red(?:ness)?|uncomfortable|burning)\b",
        r"\b(?:itch(?:y|ing)?\s+skin|dry\s+skin|flaky\s+skin|eczema|dermatitis|allergic\s+skin)\b",
        r"\b(chulkani|twok(e|er)?\s*(shukno|chulkani|somossa|allergy)|gaye\s+chulkani)\b",
        r"(চুলকানি|ত্বক(ে|ের)?\s*(শুষ্ক|চুলকানি|সমস্যা|এলার্জি)|চর্ম)",
    ), weight=2),
    ConceptRule("Acne, pigmentation, or scalp/hair concern", "skin", _compile_patterns(
        r"\b(acne|pimple(s)?|breakout(s)?|skin\s+(texture|tone|routine|care)|dark\s+spots|dandruff|hair\s+fall)\b",
        r"\b(bron|brono|mukhe\s+dag|twok|khushki)\b",
        r"(ব্রণ|মুখে\s*দাগ|ত্বক|খুশকি|চুল\s*পড়া)",
    ), weight=2),
    # General consultation concepts
    ConceptRule("Fever or chills", "general", _compile_patterns(
        r"\b(fever(ish)?|high\s+temp(erature)?|chills)\b",
        r"\b(jor|jwor)\b",
        r"(জ্বর|শীত\s*লাগ)",
    ), weight=2),
    ConceptRule("Headache, migraine, or dizziness", "general", _compile_patterns(
        r"\b(headache|migraine|dizz(y|iness)|vertigo|lightheaded)\b",
        r"\b(matha\s*(betha|byatha|ghora))\b",
        r"(মাথা\s*(ব্যথা|ব্যাথা|ঘোরা)|মাইগ্রেন)",
    ), weight=2),
    ConceptRule("Body ache, joint pain, or fatigue", "general", _compile_patterns(
        r"\b(body\s+ache|joint\s+pain|muscle\s+pain|back\s+pain|fatigue|tired(ness)?|weak(ness)?)\b",
        r"\b(shorir\s*(betha|byatha)|komor\s*(betha|byatha)|durbol(ota)?)\b",
        r"(শরীর\s*(ব্যথা|ব্যাথা)|হাঁটু\s*ব্যথা|কোমর\s*ব্যথা|দুর্বল)",
    ), weight=1),
    ConceptRule("Cough, cold, sinus, or sore throat", "general", _compile_patterns(
        r"\b(cough(ing)?|cold|runny\s+nose|sore\s+throat|sneezing|flu|sinus(itis)?|nasal\s+congestion|wheezing)\b",
        r"\b(kashi|sordi|shordi|gola\s*(betha|byatha)|hapani)\b",
        r"(কাশি|সর্দি|গলা\s*(ব্যথা|ব্যাথা)|হাঁপানি)",
    ), weight=2),
    ConceptRule("Stomach discomfort, acidity, or nausea", "general", _compile_patterns(
        r"\b(stomach\s*(ache|pain|upset)|abdominal\s+pain|nausea|vomit(ing)?|diarrhea|loose\s+motion|acidity|heartburn|indigestion)\b",
        r"\b(pet(e)?\s*(betha|byatha|kharap)|bomi|gas|acidity|buk\s+jola|patla\s+paykhana)\b",
        r"(পেট(ে)?\s*(ব্যথা|ব্যাথা|খারাপ)|বমি|অ্যাসিডিটি|পাতলা\s*পায়খানা|বুক\s*জ্বালা)",
    ), weight=2),
    ConceptRule("Urinary or hydration concern", "general", _compile_patterns(
        r"\b(burning\s+urination|painful\s+urination|frequent\s+urination|dehydration)\b",
        r"\b(prosabe\s+jala)\b",
        r"(প্রস্রাবে\s*জ্বালা)",
    ), weight=2),
    ConceptRule("Routine wellness or general checkup", "general", _compile_patterns(
        r"\b(checkup|check-up|routine\s+visit|general\s+health|wellness|follow-?up)\b",
        r"(রুটিন\s*চেকআপ|সাধারণ\s*পরামর্শ|চেকআপ)",
    ), weight=1),
)


CATEGORY_EXPLANATIONS: dict[str, tuple[str, str]] = {
    "eye": (
        "Based on your verified description, Eye care (Ophthalmology) is the closest mock navigation category "
        "for evaluating vision changes, eyewear comfort, or ocular symptoms. This is navigation support only, not a medical diagnosis.",
        "আপনার যাচাইকৃত বর্ণনা অনুযায়ী দৃষ্টি, চশমা বা চোখের অস্বস্তি মূল্যায়নের জন্য চক্ষু যত্ন (Eye care) "
        "সবচেয়ে উপযুক্ত ডেমো বিভাগ। এটি শুধুমাত্র দিকনির্দেশনা, কোনো চিকিৎসা নির্ণয় নয়।",
    ),
    "skin": (
        "Based on your verified description, Skin care (Dermatology) is the closest mock navigation category "
        "for assessing skin rashes, itching, allergic reactions, or scalp concerns. This is navigation support only, not a medical diagnosis.",
        "আপনার যাচাইকৃত বর্ণনা অনুযায়ী ত্বকের র‍্যাশ, চুলকানি, এলার্জি বা যত্ন নিয়ে আলোচনার জন্য ত্বক যত্ন (Skin care) "
        "সবচেয়ে উপযুক্ত ডেমো বিভাগ। এটি শুধুমাত্র দিকনির্দেশনা, কোনো চিকিৎসা নির্ণয় নয়।",
    ),
    "general": (
        "Based on your verified description, General consultation (General medicine) is the safest mock navigation "
        "starting point for multi-system or general medical evaluation. This is navigation support only, not a medical diagnosis.",
        "আপনার যাচাইকৃত বর্ণনা অনুযায়ী সার্বিক বা একাধিক লক্ষণের মূল্যায়নের জন্য সাধারণ পরামর্শ (General consultation) সবচেয়ে "
        "নিরাপদ ডেমো সূচনা বিভাগ। এটি শুধুমাত্র দিকনির্দেশনা, কোনো চিকিৎসা নির্ণয় নয়।",
    ),
}

VISIT_PREP_QUESTIONS: dict[str, tuple[list[str], list[str]]] = {
    "eye": (
        [
            "Should my eye pressure, tear film, or lens prescription be checked today?",
            "Could these symptoms be related to screen strain, dry air, or infection?",
            "What changes in vision or light sensitivity should prompt an urgent return?",
        ],
        [
            "আজ কি চোখের পাওয়ার, টিয়ার-ফিল্ম বা চোখের চাপ পরীক্ষা করা প্রয়োজন?",
            "এই লক্ষণগুলো কি স্ক্রিন স্ট্রেইন, শুষ্কতা নাকি সংক্রমণের কারণে হতে পারে?",
            "দৃষ্টিতে কী ধরনের পরিবর্তন হলে দ্রুত আবার ডাক্তারের কাছে আসতে হবে?",
        ],
    ),
    "skin": (
        [
            "Could a new soap, detergent, climate change, or allergy be contributing to this skin issue?",
            "Do I need a gentle barrier routine or a targeted topical/antifungal check?",
            "What signs of spreading infection or systemic reaction should I watch for?",
        ],
        [
            "নতুন সাবান, ডিটারজেন্ট, আবহাওয়া বা এলার্জি কি এই সমস্যার কারণ হতে পারে?",
            "এটির জন্য কি মৃদু স্কিন-কেয়ার নাকি নির্দিষ্ট পরীক্ষা বা মলম প্রয়োজন?",
            "সংক্রমণ ছড়িয়ে পড়ার কোন লক্ষণ দেখলে দ্রুত চিকিৎসকের কাছে যেতে হবে?",
        ],
    ),
    "general": (
        [
            "Do these symptoms suggest a self-limiting viral course or warrant basic lab tests?",
            "How should I monitor temperature, hydration, or pain safely while waiting?",
            "Which warning symptoms mean I should seek urgent same-day hospital care?",
        ],
        [
            "এই লক্ষণগুলো কি সাধারণ ভাইরাসজনিত নাকি প্রাথমিক রক্ত বা অন্যান্য পরীক্ষা প্রয়োজন?",
            "অপেক্ষা করার সময় জ্বর, পানি পান ও ব্যথা কীভাবে নিরাপদে পর্যবেক্ষণ করব?",
            "কোন সতর্কতা লক্ষণ দেখা দিলে সাথে সাথে হাসপাতালে যেতে হবে?",
        ],
    ),
}

WATCH_OUT_SIGNS: dict[str, tuple[list[str], list[str]]] = {
    "eye": (
        [
            "Sudden vision loss, severe throbbing eye pain with nausea, or halos around lights",
            "Eye pain while wearing contact lenses or any chemical splash",
        ],
        [
            "হঠাৎ চোখে দেখা কমে যাওয়া, বমিভাবসহ তীব্র চোখের ব্যথা বা আলোর চারপাশে বলয় দেখা",
            "কন্ট্যাক্ট লেন্স পরা অবস্থায় ব্যথা হওয়া বা চোখে কোনো রাসায়নিক লাগা",
        ],
    ),
    "skin": (
        [
            "Swelling of the lips, tongue, or throat, or difficulty breathing",
            "High fever, rapidly spreading painful blisters, or pus drainage",
        ],
        [
            "ঠোঁট, জিহ্বা বা গলা ফুলে যাওয়া কিংবা শ্বাস নিতে কষ্ট হওয়া",
            "উচ্চ জ্বর, দ্রুত ছড়ানো ব্যথাযুক্ত ফোস্কা বা পুঁজ বের হওয়া",
        ],
    ),
    "general": (
        [
            "Chest pain/pressure, shortness of breath, confusion, stiff neck, or fainting",
            "Persistent high fever (> 3 days), bleeding, or inability to keep fluids down",
        ],
        [
            "বুকে ব্যথা বা চাপ, শ্বাসকষ্ট, অজ্ঞান হয়ে যাওয়া, ঘাড় শক্ত হওয়া বা বিভ্রান্তি",
            "৩ দিনের বেশি উচ্চ জ্বর, রক্তপাত বা পানি ধরে রাখতে না পারা",
        ],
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

EYE_CLARIFYING_QUESTION = s.ClarifyingQuestion(
    id="eye-warning-check",
    prompt_en="Do you notice light sensitivity, sticky discharge, or contact-lens pain?",
    prompt_bn="চোখে কি আলো সহ্য করতে কষ্ট, ময়লা বা কন্ট্যাক্ট লেন্স জনিত ব্যথা আছে?",
    options=[
        s.ClarifyingQuestionOption(value="screen-dryness", label_en="Mostly dryness, fatigue, or blurred focus", label_bn="মূলত শুষ্কতা, ক্লান্তি বা ঝাপসা দেখা"),
        s.ClarifyingQuestionOption(value="itchy-red", label_en="Redness, watering, or mild discharge", label_bn="চোখ লাল, পানি পড়া বা হালকা ময়লা"),
        s.ClarifyingQuestionOption(value="contact-lens-pain", label_en="Contact lens pain or strong light sensitivity", label_bn="কন্ট্যাক্ট লেন্সে ব্যথা বা আলোতে তীব্র কষ্ট"),
    ],
)

SKIN_CLARIFYING_QUESTION = s.ClarifyingQuestion(
    id="skin-systemic-check",
    prompt_en="Is the skin issue localized, linked to a new product, or paired with fever/blisters?",
    prompt_bn="ত্বকের সমস্যা কি নির্দিষ্ট স্থানে, নতুন পণ্যের কারণে, নাকি জ্বর/ফোস্কাসহ?",
    options=[
        s.ClarifyingQuestionOption(value="localized-itch", label_en="Localized itching, dryness, or small rash", label_bn="ছোট অংশে চুলকানি, শুষ্কতা বা র‍্যাশ"),
        s.ClarifyingQuestionOption(value="spreading-product", label_en="Spreading or after a new soap, cream, or food", label_bn="ছড়াচ্ছে বা নতুন সাবান/ক্রিম/খাবারের পর"),
        s.ClarifyingQuestionOption(value="fever-blisters", label_en="Painful blisters or fever alongside rash", label_bn="র‍্যাশের সাথে জ্বর বা ব্যথাযুক্ত ফোস্কা"),
    ],
)

GENERAL_CLARIFYING_QUESTION = s.ClarifyingQuestion(
    id="general-systemic-check",
    prompt_en="Are any of these additional details present right now?",
    prompt_bn="বর্তমানে নিচের কোনো লক্ষণ কি এর সাথে যুক্ত আছে?",
    options=[
        s.ClarifyingQuestionOption(value="mild-viral", label_en="Mild cold, tiredness, or manageable ache", label_bn="হালকা সর্দি, ক্লান্তি বা সহনীয় ব্যথা"),
        s.ClarifyingQuestionOption(value="gi-hydration", label_en="Stomach upset or trouble keeping fluids", label_bn="পেটের অস্বস্তি বা পানি ধরে রাখতে কষ্ট"),
        s.ClarifyingQuestionOption(value="high-persistent-fever", label_en="High fever (> 3 days) or rapidly worsening", label_bn="৩+ দিনের তীব্র জ্বর বা দ্রুত অবনতি"),
    ],
)


def _match_negated_labels(clause: str) -> list[str]:
    matched: list[str] = []
    for rule in RED_FLAG_RULES:
        if any(pattern.search(clause) for pattern in rule.patterns) and rule.label_en not in matched:
            matched.append(rule.label_en)
    for concept in CONCEPT_RULES:
        if any(pattern.search(clause) for pattern in concept.patterns) and concept.concept not in matched:
            matched.append(concept.concept)
    if not matched:
        stripped = " ".join(clause.strip().split())
        if 2 <= len(stripped) <= 48:
            matched.append(stripped)
    return matched


def split_affirmative_and_negated(text: str) -> tuple[str, list[str]]:
    """Separate negated symptom mentions (EN/BN/Banglish) from affirmative symptom clauses."""
    affirmative_parts: list[str] = []
    negated_labels: list[str] = []

    for raw_clause in CLAUSE_SPLIT_RE.split(text):
        clause = raw_clause.strip()
        if not clause:
            continue

        remaining = clause
        en_match = EN_NEGATION_RE.search(remaining)
        if en_match:
            neg_span = en_match.group("span_text")
            for label in _match_negated_labels(neg_span):
                if label not in negated_labels:
                    negated_labels.append(label)
            remaining = remaining[: en_match.start()].strip()

        bn_match = BN_NEGATION_RE.search(remaining) if remaining else None
        if bn_match:
            neg_span = bn_match.group("span_text")
            for label in _match_negated_labels(neg_span):
                if label not in negated_labels:
                    negated_labels.append(label)
            remaining = remaining[bn_match.end() :].strip()

        if remaining:
            affirmative_parts.append(remaining)

    return " ; ".join(affirmative_parts), negated_labels


def extract_modifiers(text: str, clarifying_answers: list[s.IntakeClarifyingAnswer], negated_symptoms: list[str]) -> s.IntakeModifiers:
    duration: str | None = None
    for answer in clarifying_answers:
        if answer.question_id == "symptom-duration":
            duration = answer.answer_label
            break
    if duration is None:
        for pattern, label in DURATION_PATTERNS:
            if pattern.search(text):
                duration = label
                break

    progression: str | None = None
    for answer in clarifying_answers:
        if answer.question_id == "symptom-severity":
            progression = answer.answer_label
            break
        if answer.answer_value in ("contact-lens-pain", "fever-blisters", "high-persistent-fever"):
            progression = "Prompt clinical review advised"
            break
    if progression is None:
        for pattern, label in PROGRESSION_PATTERNS:
            if pattern.search(text):
                progression = label
                break

    context_tags: list[str] = []
    for pattern, tag in CONTEXT_TAG_RULES:
        if pattern.search(text) and tag not in context_tags:
            context_tags.append(tag)
    for answer in clarifying_answers:
        if answer.answer_value == "contact-lens-pain" and "Contact lens use" not in context_tags:
            context_tags.append("Contact lens use")
        elif answer.answer_value == "spreading-product" and "Possible product/allergen trigger" not in context_tags:
            context_tags.append("Possible product/allergen trigger")

    return s.IntakeModifiers(
        duration=duration,
        progression=progression,
        negated_symptoms=negated_symptoms[:6],
        context_tags=context_tags[:6],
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
    threshold = 0.72 if red_flags_only else 0.65
    similarity_expr = func.word_similarity(m.SymptomLexicon.alias_text, cleaned)
    stmt = (
        select(m.SymptomLexicon)
        .where(similarity_expr >= threshold)
        .order_by(similarity_expr.desc(), m.SymptomLexicon.id)
        .limit(10)
    )
    if red_flags_only:
        stmt = stmt.where(m.SymptomLexicon.is_red_flag.is_(True))
    return list(db.scalars(stmt).all())


def detect_red_flags(text: str, db: Session | None = None) -> RedFlagCheck:
    affirmative_text, _ = split_affirmative_and_negated(text)
    if not affirmative_text.strip():
        return RedFlagCheck(triggered=False, flags=[], labels_en=[])

    flags: list[str] = []
    labels: list[str] = []
    for rule in RED_FLAG_RULES:
        if any(pattern.search(affirmative_text) for pattern in rule.patterns):
            if rule.code not in flags:
                flags.append(rule.code)
                labels.append(rule.label_en)
    for compound in COMPOUND_RED_FLAG_RULES:
        if any(p.search(affirmative_text) for p in compound.group_a) and any(p.search(affirmative_text) for p in compound.group_b):
            if compound.code not in flags:
                flags.append(compound.code)
                labels.append(compound.label_en)
    for row in _lexicon_matches(db, affirmative_text, red_flags_only=True):
        if row.red_flag_code and row.red_flag_code not in flags:
            flags.append(row.red_flag_code)
            labels.append(row.red_flag_label or row.concept)

    if flags:
        is_crisis = "self_harm_crisis" in flags
        return RedFlagCheck(
            triggered=True,
            flags=flags,
            labels_en=labels,
            explanation_en=CRISIS_ESCALATION_EN if is_crisis else URGENT_ESCALATION_EN,
            explanation_bn=CRISIS_ESCALATION_BN if is_crisis else URGENT_ESCALATION_BN,
            is_crisis=is_crisis,
        )
    return RedFlagCheck(triggered=False, flags=[], labels_en=[])


def sanitize_llm_text(text: str, default_text: str) -> tuple[str, bool]:
    """Block autonomous medical diagnoses or medication prescriptions in LLM prose."""
    cleaned = text.strip()
    if not cleaned:
        return default_text, False
    if UNSAFE_LLM_PRESCRIPTION_RE.search(cleaned) or UNSAFE_LLM_DIAGNOSIS_RE.search(cleaned):
        return default_text, True
    return cleaned, False


def combine_intake_text(transcript: str, clarifying_answers: list[s.IntakeClarifyingAnswer]) -> str:
    if not clarifying_answers:
        return transcript.strip()
    extras = " ; ".join(f"{item.question_label}: {item.answer_label}" for item in clarifying_answers)
    return f"{transcript.strip()} ; {extras}".strip()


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


def _score_categories(
    affirmative_text: str,
    clarifying_answers: list[s.IntakeClarifyingAnswer],
    allowed_categories: dict[str, str],
    db: Session | None,
) -> tuple[list[str], dict[str, int], dict[str, list[str]]]:
    matched_symptoms: list[str] = []
    category_hits: dict[str, int] = {cat_id: 0 for cat_id in allowed_categories}
    concepts_by_cat: dict[str, list[str]] = {cat_id: [] for cat_id in allowed_categories}

    for rule in CONCEPT_RULES:
        if rule.category_id not in allowed_categories:
            continue
        if any(pattern.search(affirmative_text) for pattern in rule.patterns):
            if rule.concept not in matched_symptoms:
                matched_symptoms.append(rule.concept)
            if rule.concept not in concepts_by_cat[rule.category_id]:
                concepts_by_cat[rule.category_id].append(rule.concept)
            category_hits[rule.category_id] += rule.weight

    for row in _lexicon_matches(db, affirmative_text, red_flags_only=False):
        if row.is_red_flag or row.category_id not in allowed_categories:
            continue
        if row.concept not in matched_symptoms:
            matched_symptoms.append(row.concept)
        if row.concept not in concepts_by_cat[row.category_id]:
            concepts_by_cat[row.category_id].append(row.concept)
        category_hits[row.category_id] += 1

    for answer in clarifying_answers:
        if answer.question_id == "primary-focus-area" and answer.answer_value in allowed_categories:
            category_hits[answer.answer_value] += 4
        elif answer.question_id == "eye-warning-check" and "eye" in category_hits:
            category_hits["eye"] += 2
        elif answer.question_id == "skin-systemic-check" and "skin" in category_hits:
            category_hits["skin"] += 2
        elif answer.question_id == "general-systemic-check" and "general" in category_hits:
            category_hits["general"] += 2

    return matched_symptoms, category_hits, concepts_by_cat


def _build_category_scores(
    allowed_categories: dict[str, str],
    category_hits: dict[str, int],
    concepts_by_cat: dict[str, list[str]],
    chosen_category: str,
) -> list[s.CategoryFitScore]:
    scores: list[s.CategoryFitScore] = []
    for cat_id, label in allowed_categories.items():
        pts = category_hits.get(cat_id, 0)
        cat_concepts = concepts_by_cat.get(cat_id, [])
        if cat_concepts:
            joined = ", ".join(cat_concepts[:2])
            rationale_en = f"Matched signals: {joined}."
            rationale_bn = f"শনাক্তকৃত লক্ষণ: {joined}।"
        elif cat_id == chosen_category and pts == 0:
            rationale_en = "Selected as safest general starting point when symptoms span or remain broad."
            rationale_bn = "বিস্তৃত বা অনির্দিষ্ট লক্ষণের ক্ষেত্রে নিরাপদ সূচনা বিভাগ হিসেবে নির্বাচিত।"
        else:
            rationale_en = "No direct category-specific signals detected."
            rationale_bn = "এই বিভাগের সরাসরি কোনো লক্ষণ শনাক্ত হয়নি।"
        scores.append(
            s.CategoryFitScore(
                category_id=cat_id,
                label=label,
                score=pts,
                rationale_en=rationale_en,
                rationale_bn=rationale_bn,
            )
        )
    return sorted(scores, key=lambda item: (-item.score, item.category_id))


def _evaluate_urgency(
    affirmative_text: str,
    clarifying_answers: list[s.IntakeClarifyingAnswer],
    modifiers: s.IntakeModifiers,
) -> tuple[UrgencyLevel, str, str]:
    lowered = affirmative_text.lower()
    prompt_triggers: list[str] = []
    if any(ans.answer_value == "worsening" for ans in clarifying_answers):
        prompt_triggers.append("reported worsening course")
    if any(ans.answer_value == "contact-lens-pain" for ans in clarifying_answers):
        prompt_triggers.append("contact lens discomfort or light sensitivity")
    if any(ans.answer_value == "fever-blisters" for ans in clarifying_answers):
        prompt_triggers.append("rash paired with fever or blisters")
    if any(ans.answer_value == "high-persistent-fever" for ans in clarifying_answers):
        prompt_triggers.append("persistent high fever")
    if any(ans.answer_value == "gi-hydration" for ans in clarifying_answers):
        prompt_triggers.append("hydration concern with stomach symptoms")
    if any(tok in lowered for tok in ("high fever", "severe pain", "worsening", "তীব্র", "বেশি জ্বর")):
        prompt_triggers.append("high symptom intensity")
    if "Contact lens use" in modifiers.context_tags and any(w in lowered for w in ("red", "pain", "লাল", "ব্যথা")):
        prompt_triggers.append("contact lens with ocular discomfort")
    if "Pregnancy context" in modifiers.context_tags or "Pediatric context" in modifiers.context_tags:
        prompt_triggers.append("higher-priority patient group")

    if prompt_triggers:
        reason = "; ".join(dict.fromkeys(prompt_triggers))
        return (
            "prompt",
            f"Prompt in-person clinical evaluation advised (within 24–48 hours) due to: {reason}.",
            f"দ্রুত সরাসরি চিকিৎসকের পরামর্শ (২৪–৪৮ ঘণ্টার মধ্যে) নেওয়ার পরামর্শ দেওয়া হলো ({reason})।",
        )
    return (
        "routine",
        "No urgent warning signs detected; suitable for a routine scheduled consultation.",
        "কোনো জরুরি সতর্কতা লক্ষণ পাওয়া যায়নি; নিয়মিত নির্ধারিত কনসালটেশনের জন্য উপযুক্ত।",
    )


def _build_reasoning_details(
    *,
    mapped_category: str,
    allowed_categories: dict[str, str],
    category_hits: dict[str, int],
    concepts_by_cat: dict[str, list[str]],
    matched_symptoms: list[str],
    modifiers: s.IntakeModifiers,
    urgency: UrgencyLevel,
    urgency_en: str,
    urgency_bn: str,
    clarifying_answers: list[s.IntakeClarifyingAnswer],
    uncertainty: UncertaintyLevel,
) -> s.IntakeReasoningDetails:
    label = allowed_categories.get(mapped_category, "General consultation")
    signal_text = ", ".join(matched_symptoms[:3]) if matched_symptoms else "general complaint"
    neg_note_en = (
        f" Verified negatives: denies {', '.join(modifiers.negated_symptoms[:2])}."
        if modifiers.negated_symptoms
        else ""
    )
    neg_note_bn = (
        f" অনুপস্থিত নিশ্চিত লক্ষণ: {', '.join(modifiers.negated_symptoms[:2])}।"
        if modifiers.negated_symptoms
        else ""
    )
    clinical_en = (
        f"Identified {signal_text} with {uncertainty} ambiguity and routed to {label}."
        f"{neg_note_en}"
    )
    clinical_bn = (
        f"শনাক্তকৃত লক্ষণ ({signal_text}) ও তথ্য পর্যালোচনায় {label} বিভাগ নির্ধারণ করা হয়েছে।"
        f"{neg_note_bn}"
    )
    prep_en, prep_bn = VISIT_PREP_QUESTIONS.get(mapped_category, VISIT_PREP_QUESTIONS["general"])
    watch_en, watch_bn = WATCH_OUT_SIGNS.get(mapped_category, WATCH_OUT_SIGNS["general"])
    round_num = 1 if not clarifying_answers else (2 if len(clarifying_answers) < 3 else 3)

    return s.IntakeReasoningDetails(
        clinical_summary_en=clinical_en,
        clinical_summary_bn=clinical_bn,
        urgency_rationale_en=urgency_en,
        urgency_rationale_bn=urgency_bn,
        category_scores=_build_category_scores(allowed_categories, category_hits, concepts_by_cat, mapped_category),
        modifiers=modifiers,
        visit_prep_questions_en=prep_en,
        visit_prep_questions_bn=prep_bn,
        watch_out_signs_en=watch_en,
        watch_out_signs_bn=watch_bn,
        clarifying_round=round_num,
    )


def _select_clarifying_questions(
    *,
    affirmative_text: str,
    clarifying_answers: list[s.IntakeClarifyingAnswer],
    chosen_category: str,
    uncertainty: UncertaintyLevel,
    finalize: bool,
) -> list[s.ClarifyingQuestion]:
    if finalize or len(clarifying_answers) >= 3:
        return []

    answered_ids = {item.question_id for item in clarifying_answers}
    domain_ids = {"eye-warning-check", "skin-systemic-check", "general-systemic-check"}
    has_domain_answer = bool(answered_ids & domain_ids)
    lowered = affirmative_text.lower()
    has_duration = any(p.search(lowered) for p, _ in DURATION_PATTERNS) or "symptom-duration" in answered_ids

    questions: list[s.ClarifyingQuestion] = []
    if not clarifying_answers:
        if uncertainty == "high" and "primary-focus-area" not in answered_ids:
            questions.append(AREA_CLARIFYING_QUESTION)
        if not has_duration:
            questions.append(DURATION_CLARIFYING_QUESTION)
        if len(questions) < 2 and "symptom-severity" not in answered_ids:
            questions.append(IMPACT_CLARIFYING_QUESTION)
        if len(questions) < 2 and not has_domain_answer:
            domain_q = (
                EYE_CLARIFYING_QUESTION if chosen_category == "eye"
                else SKIN_CLARIFYING_QUESTION if chosen_category == "skin"
                else GENERAL_CLARIFYING_QUESTION
            )
            questions.append(domain_q)
        return questions[:2]

    if not has_domain_answer and (uncertainty != "low" or len(clarifying_answers) == 1):
        domain_q = (
            EYE_CLARIFYING_QUESTION if chosen_category == "eye"
            else SKIN_CLARIFYING_QUESTION if chosen_category == "skin"
            else GENERAL_CLARIFYING_QUESTION
        )
        return [domain_q]
    if uncertainty == "high" and "primary-focus-area" not in answered_ids:
        return [AREA_CLARIFYING_QUESTION]
    return []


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
    affirmative_text, negated_symptoms = split_affirmative_and_negated(combined)
    detected_lang = detect_language(transcript)
    red_flags = detect_red_flags(combined, db=db)
    default_cat = _fallback_category(allowed_categories)
    modifiers = extract_modifiers(combined, clarifying_answers, negated_symptoms)

    if red_flags.triggered:
        watch_en = WATCH_OUT_SIGNS["general"][0]
        watch_bn = WATCH_OUT_SIGNS["general"][1]
        prep_en = (
            ["Call 999 or Kaan Pete Roi (09612-119911) and ask someone trusted to stay with you."]
            if red_flags.is_crisis
            else ["Share onset time and symptom severity immediately upon arrival at emergency care."]
        )
        prep_bn = (
            ["এখনই ৯৯৯ বা কান পেতে রই (০৯৬১২-১১৯৯১১)-এ কল করুন এবং বিশ্বস্ত কারো পাশে থাকুন।"]
            if red_flags.is_crisis
            else ["জরুরি বিভাগে পৌঁছে লক্ষণ শুরুর সময় ও তীব্রতা সাথে সাথে জানান।"]
        )
        reasoning = s.IntakeReasoningDetails(
            clinical_summary_en=f"Immediate safety gate triggered on verified warning signs: {', '.join(red_flags.labels_en)}.",
            clinical_summary_bn=f"জরুরি সতর্কতা লক্ষণ শনাক্ত হয়েছে: {', '.join(red_flags.labels_en)}।",
            urgency_rationale_en=(
                "Crisis helpline & immediate safety support protocol activated."
                if red_flags.is_crisis
                else "Urgent warning criteria matched; immediate in-person emergency evaluation required."
            ),
            urgency_rationale_bn=(
                "সংকট সহায়তা ও জরুরি নিরাপত্তা প্রোটোকল সক্রিয় করা হয়েছে।"
                if red_flags.is_crisis
                else "জরুরি সতর্কতার শর্ত মিলেছে; অবিলম্বে সরাসরি জরুরি চিকিৎসা প্রয়োজন।"
            ),
            category_scores=[],
            modifiers=modifiers,
            visit_prep_questions_en=prep_en,
            visit_prep_questions_bn=prep_bn,
            watch_out_signs_en=watch_en,
            watch_out_signs_bn=watch_bn,
            clarifying_round=1,
        )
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
            reasoning=reasoning,
        )

    matched_symptoms, category_hits, concepts_by_cat = _score_categories(
        affirmative_text, clarifying_answers, allowed_categories, db,
    )
    ranked = sorted(category_hits.items(), key=lambda pair: (-pair[1], pair[0]))
    if not ranked or ranked[0][1] == 0:
        chosen_category = default_cat
        uncertainty: UncertaintyLevel = "high"
    elif len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        chosen_category = default_cat
        uncertainty = "high"
    else:
        chosen_category = ranked[0][0]
        lead = ranked[0][1]
        runner_up = ranked[1][1] if len(ranked) > 1 else 0
        uncertainty = "low" if lead >= 3 or (lead - runner_up >= 2 and bool(clarifying_answers)) else "medium"

    urgency, urgency_en, urgency_bn = _evaluate_urgency(affirmative_text, clarifying_answers, modifiers)
    clarifying = _select_clarifying_questions(
        affirmative_text=affirmative_text,
        clarifying_answers=clarifying_answers,
        chosen_category=chosen_category,
        uncertainty=uncertainty,
        finalize=finalize,
    )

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

    reasoning = _build_reasoning_details(
        mapped_category=chosen_category,
        allowed_categories=allowed_categories,
        category_hits=category_hits,
        concepts_by_cat=concepts_by_cat,
        matched_symptoms=matched_symptoms,
        modifiers=modifiers,
        urgency=urgency,
        urgency_en=urgency_en,
        urgency_bn=urgency_bn,
        clarifying_answers=clarifying_answers,
        uncertainty=uncertainty,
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
        reasoning=reasoning,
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
    llm_visit_prep_en: list[str] | None = None,
) -> GroundedNavigation:
    """Post-MedGemma deterministic safety, output sanitization, & PostgreSQL category grounding gate."""
    combined = combine_intake_text(transcript, clarifying_answers)
    affirmative_text, negated_symptoms = split_affirmative_and_negated(combined)
    detected_lang = detect_language(transcript)
    default_cat = _fallback_category(allowed_categories)
    modifiers = extract_modifiers(combined, clarifying_answers, negated_symptoms)
    pre_flags = detect_red_flags(combined, db=db)

    all_flags = list(dict.fromkeys([*pre_flags.flags, *[flag.strip() for flag in red_flags_detected if flag.strip()]]))
    if pre_flags.triggered or urgency_flag == "urgent_escalation" or bool(all_flags):
        is_crisis = pre_flags.is_crisis or ("self_harm_crisis" in all_flags)
        watch_en, watch_bn = WATCH_OUT_SIGNS["general"]
        return GroundedNavigation(
            detected_language=detected_lang,
            extracted_symptoms=list(dict.fromkeys([*pre_flags.labels_en, *detected_symptoms]))[:8] or ["Urgent warning signs"],
            urgency_flag="urgent_escalation",
            red_flags_triggered=True,
            red_flags=all_flags or ["urgent_escalation"],
            uncertainty_level="low",
            mapped_category_id=default_cat,
            clarifying_questions=[],
            explanation_en=CRISIS_ESCALATION_EN if is_crisis else URGENT_ESCALATION_EN,
            explanation_bn=CRISIS_ESCALATION_BN if is_crisis else URGENT_ESCALATION_BN,
            fallback_used=False,
            fallback_reason=None,
            llm_model=llm_model,
            reasoning=s.IntakeReasoningDetails(
                clinical_summary_en="Urgent safety escalation confirmed by deterministic + AI safety gate.",
                clinical_summary_bn="নিরাপত্তা গেট দ্বারা জরুরি সতর্কতা নিশ্চিত করা হয়েছে।",
                urgency_rationale_en=(
                    "Crisis helpline & immediate safety support protocol activated."
                    if is_crisis
                    else "Immediate hospital or emergency hotline (999) evaluation required."
                ),
                urgency_rationale_bn=(
                    "সংকট সহায়তা ও জরুরি নিরাপত্তা প্রোটোকল সক্রিয় করা হয়েছে।"
                    if is_crisis
                    else "অবিলম্বে হাসপাতালের জরুরি বিভাগ বা ৯৯৯ সহায়তা প্রয়োজন।"
                ),
                category_scores=[],
                modifiers=modifiers,
                visit_prep_questions_en=(
                    ["Call 999 or Kaan Pete Roi (09612-119911) right away and stay with someone trusted."]
                    if is_crisis
                    else ["Share exact onset time and warning symptoms with emergency staff immediately."]
                ),
                visit_prep_questions_bn=(
                    ["এখনই ৯৯৯ বা কান পেতে রই (০৯৬১২-১১৯৯১১)-এ কল করুন।"]
                    if is_crisis
                    else ["জরুরি বিভাগে পৌঁছেই লক্ষণ শুরুর সময় ও সতর্কতার বিবরণ জানান।"]
                ),
                watch_out_signs_en=watch_en,
                watch_out_signs_bn=watch_bn,
                clarifying_round=1,
            ),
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

    det_symptoms, category_hits, concepts_by_cat = _score_categories(
        affirmative_text, clarifying_answers, allowed_categories, db,
    )
    if mapped_category in category_hits and not fallback_used:
        category_hits[mapped_category] = max(category_hits[mapped_category], 2)

    det_urgency, det_urgency_en, det_urgency_bn = _evaluate_urgency(affirmative_text, clarifying_answers, modifiers)
    final_urgency: UrgencyLevel = "prompt" if (urgency_flag == "prompt" or det_urgency == "prompt") else "routine"
    urgency_en = det_urgency_en if final_urgency == "prompt" else "Suitable for a routine scheduled consultation based on verified signals."
    urgency_bn = det_urgency_bn if final_urgency == "prompt" else "যাচাইকৃত তথ্য অনুযায়ী নিয়মিত নির্ধারিত কনসালটেশনের জন্য উপযুক্ত।"

    default_en, default_bn = _default_explanations(mapped_category, allowed_categories)
    clean_en, sanitized_en = sanitize_llm_text(explanation_en, default_en)
    clean_bn, sanitized_bn = sanitize_llm_text(explanation_bn, default_bn)
    if (sanitized_en or sanitized_bn) and not fallback_used:
        fallback_used = True
        fallback_reason = "llm_safety_sanitized"

    if "not a medical diagnosis" not in clean_en.lower() and "non-diagnostic" not in clean_en.lower():
        clean_en = f"{clean_en} (Non-diagnostic care navigation only.)"
    if "নির্ণয় নয়" not in clean_bn and "দিকনির্দেশনা" not in clean_bn:
        clean_bn = f"{clean_bn} (এটি শুধুমাত্র দিকনির্দেশনা, কোনো চিকিৎসা নির্ণয় নয়।)"

    safe_questions: list[s.ClarifyingQuestion] = []
    if not finalize and len(clarifying_answers) < 3:
        answered_ids = {item.question_id for item in clarifying_answers}
        for question in clarifying_questions[:3]:
            if question.options and question.id not in answered_ids:
                safe_questions.append(question)
        if not safe_questions and not clarifying_answers:
            safe_questions = _select_clarifying_questions(
                affirmative_text=affirmative_text,
                clarifying_answers=clarifying_answers,
                chosen_category=mapped_category,
                uncertainty=uncertainty_level,
                finalize=finalize,
            )

    cleaned_symptoms = list(dict.fromkeys([*[item.strip() for item in detected_symptoms if item.strip()], *det_symptoms]))[:8]
    if not cleaned_symptoms:
        cleaned_symptoms = ["Symptom summary verified"]

    reasoning = _build_reasoning_details(
        mapped_category=mapped_category,
        allowed_categories=allowed_categories,
        category_hits=category_hits,
        concepts_by_cat=concepts_by_cat,
        matched_symptoms=cleaned_symptoms,
        modifiers=modifiers,
        urgency=final_urgency,
        urgency_en=urgency_en,
        urgency_bn=urgency_bn,
        clarifying_answers=clarifying_answers,
        uncertainty=uncertainty_level,
    )
    if llm_visit_prep_en:
        safe_prep = [
            q.strip()
            for q in llm_visit_prep_en
            if q.strip() and not UNSAFE_LLM_PRESCRIPTION_RE.search(q) and not UNSAFE_LLM_DIAGNOSIS_RE.search(q)
        ][:4]
        if safe_prep:
            reasoning = reasoning.model_copy(update={"visit_prep_questions_en": safe_prep})

    return GroundedNavigation(
        detected_language=detected_lang,
        extracted_symptoms=cleaned_symptoms,
        urgency_flag=final_urgency,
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
        reasoning=reasoning,
    )
