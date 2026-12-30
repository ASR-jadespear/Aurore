import { consultationCategories } from '../assessment/demo-questionnaire.ts'
import type {
  CategoryFitScore,
  CompletedAssessment,
  IntakeClarifyingAnswer,
  IntakeModifiers,
  IntakeReasoningDetails,
  IntakeUrgency,
  UncertaintyLevel,
} from '../assessment/models.ts'
import type { ClarifyingQuestion, IntakeAnalyzeResponse, SymptomIntakeRequestPayload } from './models.ts'

const BENGALI_CHAR_RE = /[\u0980-\u09FF]/
const LATIN_CHAR_RE = /[A-Za-z]/

const BANGLISH_HINTS = new Set([
  'amar', 'amader', 'ami', 'betha', 'byatha', 'jor', 'jwor', 'chokh', 'chokhe', 'chulkani',
  'kashi', 'sordi', 'shordi', 'shashkosto', 'shash', 'din', 'dhore', 'matha', 'buk', 'buke', 'twok',
  'jhapsa', 'choshma', 'pet', 'pete', 'bomi', 'lal', 'fule', 'daat', 'daad', 'nei', 'nai', 'kintu', 'hapani',
])

const DURATION_PATTERNS: readonly { pattern: RegExp; label: string }[] = [
  { pattern: /\b(today|tonight|this\s+morning|few\s+hours?|ajke)\b|ঘণ্টা|আজ/i, label: '< 24 hours / acute onset' },
  { pattern: /\b([2-7]\s*days?|few\s+days?|couple\s+of\s+days?|gotokal|yesterday|[2-7]\s*din)\b|দিন/i, label: '2–7 days' },
  { pattern: /\b(weeks?|soptaho|more\s+than\s+a\s+week)\b|সপ্তাহ/i, label: '1+ weeks' },
  { pattern: /\b(months?|years?|chronic|mash|bochor)\b|মাস|বছর/i, label: 'Long-standing (weeks/months)' },
]

const PROGRESSION_PATTERNS: readonly { pattern: RegExp; label: string }[] = [
  { pattern: /\b(worsening|getting\s+worse|spreading\s+fast|severe|intense)\b|বাড়ছে|বাড়ছে|তীব্র/i, label: 'Worsening / intense' },
  { pattern: /\b(sudden|suddenly|abrupt|hothat)\b|হঠাৎ/i, label: 'Sudden onset' },
  { pattern: /\b(gradual|slowly|intermittent|on\s+and\s+off)\b|মাঝে\s+মাঝে/i, label: 'Gradual / intermittent' },
  { pattern: /\b(mild|manageable|slight|minor)\b|হালকা/i, label: 'Mild / manageable' },
]

const CONTEXT_TAG_RULES: readonly { pattern: RegExp; tag: string }[] = [
  { pattern: /\b(screen|laptop|computer|phone|monitor|reading)\b|স্ক্রিন|মোবাইল/i, tag: 'Screen / near-work strain' },
  { pattern: /\bcontact\s+lens(es)?\b|ল্যান্স|লেন্স/i, tag: 'Contact lens use' },
  { pattern: /\b(soap|cream|lotion|detergent|cosmetic|food|allergy)\b|সাবান|ক্রিম|এলার্জি/i, tag: 'Possible product/allergen trigger' },
  { pattern: /\b(after\s+eat(ing)?|meal|spicy|empty\s+stomach)\b|খাওয়ার/i, tag: 'Meal-related' },
  { pattern: /\b(pregnant|pregnancy)\b|গর্ভবতী|গর্ভাবস্থ/i, tag: 'Pregnancy context' },
  { pattern: /\b(baby|infant|newborn|toddler)\b|শিশু|বাচ্চা|নবজাতক/i, tag: 'Pediatric context' },
]

const URGENT_EN =
  'Your description includes urgent warning signs. This prototype cannot provide medical diagnosis or emergency triage. Please seek immediate in-person emergency care (call 999 in Bangladesh or go to the nearest hospital emergency department).'

const URGENT_BN =
  'আপনার বর্ণনায় জরুরি সতর্কতা লক্ষণ রয়েছে। এই প্রোটোটাইপ কোনো চিকিৎসা নির্ণয় বা জরুরি ট্রায়াজ দিতে পারে না। অনুগ্রহ করে অবিলম্বে নিকটস্থ হাসপাতালের জরুরি বিভাগে যান অথবা ৯৯৯-এ কল করুন।'

const CRISIS_EN =
  'You matter, and immediate human support is available. If you feel unsafe or are thinking about hurting yourself, please call 999 (Bangladesh emergency services) or Kaan Pete Roi emotional support helpline at 09612-119911 right away, reach out to someone trusted nearby, or visit the nearest hospital emergency department.'

const CRISIS_BN =
  'আপনার জীবন মূল্যবান এবং এই মুহূর্তে জরুরি মানবিক সহায়তা পাওয়া সম্ভব। অনুগ্রহ করে এখনই ৯৯৯ (জরুরি সেবা) অথবা কান পেতে রই হেল্পলাইনে (০৯৬১২-১১৯৯১১) কল করুন, বিশ্বস্ত কারো সাথে কথা বলুন, অথবা নিকটস্থ হাসপাতালের জরুরি বিভাগে যান।'

const CLAUSE_SPLIT_RE = /[,;.\n!]+|\b(?:but|however|except|though|kintu|tobe)\b|\s+(?:কিন্তু|তবে)\s+/i
const EN_NEGATION_RE =
  /\b(?:no|not(?!\s+(?:only|just|merely)\b)|without|denies|denied|never|absence\s+of|free\s+of|do\s+not\s+have|don'?t\s+have|does\s+not\s+have|doesn'?t\s+have|did\s+not\s+have|didn'?t\s+have|have\s+not\s+had|haven'?t\s+had|negative\s+for|ruled\s+out)\s+(.+)/i
const BN_NEGATION_RE = /(.+?)\s+(?:nei|nai|chara|hoyni|hocche\s+na|korche\s+na|na|নেই|নাই|ছাড়া|হয়নি|হচ্ছে\s*না|করছে\s*না|নয়)\b(?:\s+|$)/i

const RED_FLAG_RULES: readonly { code: string; label: string; patterns: readonly RegExp[] }[] = [
  {
    code: 'self_harm_crisis',
    label: 'Immediate crisis / self-harm safety support',
    patterns: [/\b(suicid(al|e)|kill\s+myself|end\s+my\s+life|hurt\s+myself|want\s+to\s+die)\b/i, /(আত্মহত্যা|নিজেকে\s*ক্ষতি|বাঁচতে\s*ইচ্ছা\s*করছে\s*না)/],
  },
  {
    code: 'chest_pain_or_pressure',
    label: 'Chest pain or pressure',
    patterns: [/\bchest(?:\s+\w+){0,2}\s+(pain|tightness|pressure|heaviness)\b/i, /\bbuk(e|er)?(?:\s+\w+){0,2}\s*(betha|byatha|chap)\b/i, /বুক(ে|ের)?(?:\s+\S+){0,2}\s*(ব্যথা|ব্যাথা|চাপ)/],
  },
  {
    code: 'breathing_distress',
    label: 'Severe breathing difficulty',
    patterns: [/\b(can'?t|cannot|unable\s+to|hard\s+to|difficulty|trouble)\s+breath(e|ing)\b/i, /\bshortness\s+of\s+breath\b/i, /\b(shash\s*kosto|shashkosto)\b/i, /(শ্বাসকষ্ট|শ্বাস\s*নিতে\s*কষ্ট)/],
  },
  {
    code: 'neuro_or_consciousness_warning',
    label: 'Sudden weakness, fainting, confusion, stiff neck, or seizure',
    patterns: [
      /\b(unconscious|fainted|fainting|seizure|slurred\s+speech|face\s+droop|thunderclap\s+headache|confused|disoriented)\b/i,
      /\b(oggyan|khichuni)\b/i,
      /(অজ্ঞান|খিঁচুনি|মুখ\s*বেঁকে|অসংলগ্ন\s*কথা)/,
    ],
  },
  {
    code: 'severe_bleeding_or_trauma',
    label: 'Severe bleeding, hematemesis, or black stool',
    patterns: [/\b(heavy\s+bleeding|vomiting\s+blood|coughing\s+up?\s+blood|black\s+tarry\s+stool|overdose|poison(ed|ing)?)\b/i, /\b(rokto\s+bomi)\b/i, /(রক্ত\s*বমি|প্রচুর\s*রক্তপাত|কালো\s*পায়খানা)/],
  },
  {
    code: 'sudden_vision_loss_or_eye_trauma',
    label: 'Sudden vision loss or eye chemical/trauma emergency',
    patterns: [/\bsudden(ly)?\s+(blind|vision\s+loss|lost\s+vision)\b/i, /\b(chemical|acid)\s+in\s+(my\s+)?eye\b/i, /(হঠাৎ\s*চোখে\s*দেখা\s*বন্ধ|চোখে\s*(এসিড|আঘাত))/],
  },
  {
    code: 'severe_allergic_swelling',
    label: 'Anaphylaxis or airway/facial swelling',
    patterns: [/\b((?:throat|tongue|lips?|face)\s+(?:swelling|swollen|closing)|anaphylaxis)\b/i, /\b(gola|jibha|thot)\s+fule\b/i, /(গলা\s*ফুলে|জিহ্বা\s*ফুলে|ঠোঁট\s*ফুলে)/],
  },
  {
    code: 'dehydration_unable_to_keep_fluids',
    label: 'Severe dehydration or inability to keep fluids down',
    patterns: [/\b(can'?t|cannot|unable\s+to)\s+keep\s+(water|fluids?|liquids?)\s+down\b/i, /পানি\s*ধরে\s*রাখতে\s*পারছে\s*না/],
  },
]

const COMPOUND_RED_FLAG_RULES: readonly { code: string; label: string; groupA: readonly RegExp[]; groupB: readonly RegExp[] }[] = [
  {
    code: 'meningitis_or_sepsis_warning',
    label: 'Fever with stiff neck, confusion, or non-blanching rash',
    groupA: [/\b(fever|high\s+temp|jor|jwor)\b/i, /জ্বর/],
    groupB: [/\b(stiff\s+neck|confusion|confused|purple\s+spots)\b/i, /(ঘাড়\s*শক্ত|বিভ্রান্ত)/],
  },
  {
    code: 'dengue_or_hemorrhagic_warning',
    label: 'Fever with bleeding, severe abdominal pain, or persistent vomiting',
    groupA: [/\b(fever|high\s+temp|jor|jwor|dengue)\b/i, /(জ্বর|ডেঙ্গু)/],
    groupB: [/\b(gum\s+bleeding|nose\s*bleed|severe\s+(?:stomach|abdominal)\s+pain|persistent\s+vomiting)\b/i, /(মাড়ি\s*থেকে\s*রক্ত|নাক\s*দিয়ে\s*রক্ত|তীব্র\s*পেটে\s*ব্যথা)/],
  },
  {
    code: 'obstetric_warning',
    label: 'Pregnancy warning signs (bleeding, severe pain, or vision changes)',
    groupA: [/\b(pregnant|pregnancy)\b/i, /(গর্ভবতী|গর্ভাবস্থ)/],
    groupB: [/\b(bleeding|severe\s+pain|blur(ry|red)\s+vision|severe\s+headache)\b/i, /(রক্তপাত|তীব্র\s*ব্যথা|ঝাপসা\s*দেখা)/],
  },
  {
    code: 'pediatric_danger_sign',
    label: 'Infant or young child danger signs',
    groupA: [/\b(newborn|infant|baby|\b[1-9]\s*(?:month|week|day)s?\s*old)\b/i, /(নবজাতক|শিশু|বাচ্চা)/],
    groupB: [/\b(fever|lethargic|unresponsive|unable\s+to\s+(?:feed|drink)|seizure)\b/i, /(জ্বর|খেতে\s*পারছে\s*না|নিস্তেজ)/],
  },
]

const CONCEPT_RULES: readonly { concept: string; categoryId: 'eye' | 'skin' | 'general'; weight: number; patterns: readonly RegExp[] }[] = [
  { concept: 'Blurry vision or floaters', categoryId: 'eye', weight: 2, patterns: [/\b(blur(ry|red)?\s*(vision|sight|eye)?|double\s+vision|floaters?|vision\s+check)\b/i, /\bjhapsa\b/i, /ঝাপসা/] },
  { concept: 'Eyewear or screen eye strain', categoryId: 'eye', weight: 2, patterns: [/\b(glasses|contact\s+lens(es)?|eyewear|eye\s+strain|screens?)\b/i, /\bchoshma\b/i, /চশমা|ল্যান্স|লেন্স/] },
  { concept: 'Eye redness, dryness, discharge, or discomfort', categoryId: 'eye', weight: 2, patterns: [/\b(?:eyes?|eyelids?)(?:\s+\w+){0,3}\s+(?:pain|hurts?|ache|itch(?:y|ing)?|red(?:ness)?|dry(?:ness)?|discharge|discomfort|uncomfortable|sore)\b/i, /\b(pink\s+eye|conjunctivitis|dry\s+eyes?|red\s+eyes?|itchy\s+eyes?)\b/i, /\bchokh(e|er)?\b/i, /চোখ/] },
  { concept: 'Eye light sensitivity', categoryId: 'eye', weight: 2, patterns: [/\b(light\s+sensitiv(e|ity)|photophobia|glare)\b/i, /আলো\s*সহ্য/] },
  { concept: 'Skin rash, hives, or fungal patches', categoryId: 'skin', weight: 2, patterns: [/\b(rash(es)?|hives|bumps|spots|patches|ringworm|fungal|blisters?)\b/i, /\b(fuskuri|daat|daad)\b/i, /(র‍্যাশ|ফুসকুড়ি|দাদ|আমবাত)/] },
  { concept: 'Skin itching, dryness, or allergy', categoryId: 'skin', weight: 2, patterns: [/\b(?:skin|scalp)(?:\s+\w+){0,3}\s+(?:itch(?:y|ing)?|dry(?:ness)?|irritat(?:ed|ing|ion)|allergy|red(?:ness)?|uncomfortable)\b/i, /\b(itch(y|ing)?\s+skin|dry\s+skin|eczema)\b/i, /\b(chulkani|twok)\b/i, /(চুলকানি|ত্বক|চর্ম|এলার্জি)/] },
  { concept: 'Acne, pigmentation, or scalp/hair concern', categoryId: 'skin', weight: 2, patterns: [/\b(acne|pimple(s)?|dandruff|hair\s+fall|skin\s+(tone|texture|routine))\b/i, /\b(bron|khushki)\b/i, /(ব্রণ|খুশকি|চুল\s*পড়া)/] },
  { concept: 'Fever or chills', categoryId: 'general', weight: 2, patterns: [/\b(fever(ish)?|chills)\b/i, /\b(jor|jwor)\b/i, /জ্বর/] },
  { concept: 'Headache, migraine, or dizziness', categoryId: 'general', weight: 2, patterns: [/\b(headache|migraine|dizz(y|iness)|vertigo)\b/i, /\bmatha\s*(betha|byatha|ghora)\b/i, /মাথা\s*(ব্যথা|ব্যাথা|ঘোরা)|মাইগ্রেন/] },
  { concept: 'Body ache, joint pain, or fatigue', categoryId: 'general', weight: 1, patterns: [/\b(body\s+ache|joint\s+pain|back\s+pain|fatigue|tired|weakness)\b/i, /\b(durbol|komor\s*betha)\b/i, /শরীর\s*ব্যথা|দুর্বল/] },
  { concept: 'Cough, cold, sinus, or sore throat', categoryId: 'general', weight: 2, patterns: [/\b(cough|cold|sore\s+throat|runny\s+nose|sinus|wheezing)\b/i, /\b(kashi|sordi|hapani)\b/i, /(কাশি|সর্দি|গলা\s*ব্যথা|হাঁপানি)/] },
  { concept: 'Stomach discomfort, acidity, or nausea', categoryId: 'general', weight: 2, patterns: [/\b(stomach\s*(ache|pain)|nausea|vomit(ing)?|diarrhea|acidity|indigestion)\b/i, /\b(pet(e)?\s*betha|bomi|patla\s*paykhana)\b/i, /(পেট|বমি|অ্যাসিডিটি|পাতলা\s*পায়খানা)/] },
  { concept: 'Urinary or hydration concern', categoryId: 'general', weight: 2, patterns: [/\b(burning\s+urination|dehydration)\b/i, /প্রস্রাবে\s*জ্বালা/] },
]

const CLARIFYING_DURATION: ClarifyingQuestion = {
  id: 'symptom-duration',
  promptEn: 'How long have you noticed this?',
  promptBn: 'আপনি কতদিন ধরে এটি অনুভব করছেন?',
  options: [
    { value: 'today', labelEn: 'Started today (under 24 hours)', labelBn: 'আজ শুরু হয়েছে (২৪ ঘণ্টার কম)' },
    { value: 'few-days', labelEn: 'A few days (2–7 days)', labelBn: 'কয়েক দিন ধরে (২–৭ দিন)' },
    { value: 'over-week', labelEn: 'More than a week', labelBn: 'এক সপ্তাহের বেশি' },
    { value: 'unsure', labelEn: 'Not sure', labelBn: 'নিশ্চিত নই' },
  ],
}

const CLARIFYING_IMPACT: ClarifyingQuestion = {
  id: 'symptom-severity',
  promptEn: 'How much is it affecting daily activities right now?',
  promptBn: 'এটি বর্তমানে আপনার দৈনন্দিন কাজে কতটা প্রভাব ফেলছে?',
  options: [
    { value: 'mild', labelEn: 'Mild — noticeable but manageable', labelBn: 'হালকা — বোঝা যায় তবে সামলানো যায়' },
    { value: 'moderate', labelEn: 'Moderate — disruptive to daily routine', labelBn: 'মাঝারি — দৈনন্দিন কাজে ব্যাঘাত ঘটছে' },
    { value: 'worsening', labelEn: 'Getting worse quickly', labelBn: 'দ্রুত বাড়ছে' },
    { value: 'routine-check', labelEn: 'Mostly a routine question', labelBn: 'মূলত সাধারণ জানার জন্য' },
  ],
}

const CLARIFYING_AREA: ClarifyingQuestion = {
  id: 'primary-focus-area',
  promptEn: 'Which area feels like the main priority for this visit?',
  promptBn: 'এই ভিজিটের জন্য কোন বিষয়টি সবচেয়ে গুরুত্বপূর্ণ মনে হচ্ছে?',
  options: [
    { value: 'eye', labelEn: 'Eye comfort or vision', labelBn: 'চোখের আরাম বা দৃষ্টি' },
    { value: 'skin', labelEn: 'Skin appearance or itching', labelBn: 'ত্বকের পরিবর্তন বা চুলকানি' },
    { value: 'general', labelEn: 'General health / multiple symptoms', labelBn: 'সাধারণ স্বাস্থ্য / একাধিক লক্ষণ' },
  ],
}

const CLARIFYING_EYE: ClarifyingQuestion = {
  id: 'eye-warning-check',
  promptEn: 'Do you notice light sensitivity, sticky discharge, or contact-lens pain?',
  promptBn: 'চোখে কি আলো সহ্য করতে কষ্ট, ময়লা বা কন্ট্যাক্ট লেন্স জনিত ব্যথা আছে?',
  options: [
    { value: 'screen-dryness', labelEn: 'Mostly dryness, fatigue, or blurred focus', labelBn: 'মূলত শুষ্কতা, ক্লান্তি বা ঝাপসা দেখা' },
    { value: 'itchy-red', labelEn: 'Redness, watering, or mild discharge', labelBn: 'চোখ লাল, পানি পড়া বা হালকা ময়লা' },
    { value: 'contact-lens-pain', labelEn: 'Contact lens pain or strong light sensitivity', labelBn: 'কন্ট্যাক্ট লেন্সে ব্যথা বা আলোতে তীব্র কষ্ট' },
  ],
}

const CLARIFYING_SKIN: ClarifyingQuestion = {
  id: 'skin-systemic-check',
  promptEn: 'Is the skin issue localized, linked to a new product, or paired with fever/blisters?',
  promptBn: 'ত্বকের সমস্যা কি নির্দিষ্ট স্থানে, নতুন পণ্যের কারণে, নাকি জ্বর/ফোস্কাসহ?',
  options: [
    { value: 'localized-itch', labelEn: 'Localized itching, dryness, or small rash', labelBn: 'ছোট অংশে চুলকানি, শুষ্কতা বা র‍্যাশ' },
    { value: 'spreading-product', labelEn: 'Spreading or after a new soap, cream, or food', labelBn: 'ছড়াচ্ছে বা নতুন সাবান/ক্রিম/খাবারের পর' },
    { value: 'fever-blisters', labelEn: 'Painful blisters or fever alongside rash', labelBn: 'র‍্যাশের সাথে জ্বর বা ব্যথাযুক্ত ফোস্কা' },
  ],
}

const CLARIFYING_GENERAL: ClarifyingQuestion = {
  id: 'general-systemic-check',
  promptEn: 'Are any of these additional details present right now?',
  promptBn: 'বর্তমানে নিচের কোনো লক্ষণ কি এর সাথে যুক্ত আছে?',
  options: [
    { value: 'mild-viral', labelEn: 'Mild cold, tiredness, or manageable ache', labelBn: 'হালকা সর্দি, ক্লান্তি বা সহনীয় ব্যথা' },
    { value: 'gi-hydration', labelEn: 'Stomach upset or trouble keeping fluids', labelBn: 'পেটের অস্বস্তি বা পানি ধরে রাখতে কষ্ট' },
    { value: 'high-persistent-fever', labelEn: 'High fever (> 3 days) or rapidly worsening', labelBn: '৩+ দিনের তীব্র জ্বর বা দ্রুত অবনতি' },
  ],
}

const EXPLANATIONS: Record<'eye' | 'skin' | 'general', { en: string; bn: string }> = {
  eye: {
    en: 'Based on your verified description, Eye care (Ophthalmology) is the closest mock navigation category. This is navigation support only, not a medical diagnosis.',
    bn: 'আপনার যাচাইকৃত বর্ণনা অনুযায়ী চক্ষু যত্ন (Eye care) সবচেয়ে উপযুক্ত ডেমো বিভাগ। এটি শুধুমাত্র দিকনির্দেশনা, কোনো চিকিৎসা নির্ণয় নয়।',
  },
  skin: {
    en: 'Based on your verified description, Skin care (Dermatology) is the closest mock navigation category. This is navigation support only, not a medical diagnosis.',
    bn: 'আপনার যাচাইকৃত বর্ণনা অনুযায়ী ত্বক যত্ন (Skin care) সবচেয়ে উপযুক্ত ডেমো বিভাগ। এটি শুধুমাত্র দিকনির্দেশনা, কোনো চিকিৎসা নির্ণয় নয়।',
  },
  general: {
    en: 'Based on your verified description, General consultation (General medicine) is the safest mock navigation starting point. This is navigation support only, not a medical diagnosis.',
    bn: 'আপনার যাচাইকৃত বর্ণনা অনুযায়ী সাধারণ পরামর্শ (General consultation) সবচেয়ে নিরাপদ ডেমো সূচনা বিভাগ। এটি শুধুমাত্র দিকনির্দেশনা, কোনো চিকিৎসা নির্ণয় নয়।',
  },
}

const VISIT_PREP: Record<'eye' | 'skin' | 'general', { en: string[]; bn: string[]; watchEn: string[]; watchBn: string[] }> = {
  eye: {
    en: [
      'Should my eye pressure, tear film, or lens prescription be checked today?',
      'Could these symptoms stem from screen strain, dryness, or mild conjunctivitis?',
      'Which warning signs in vision mean I should seek urgent re-evaluation?',
    ],
    bn: [
      'আজ কি চোখের পাওয়ার, টিয়ার-ফিল্ম বা চোখের চাপ পরীক্ষা করা প্রয়োজন?',
      'এই লক্ষণগুলো কি স্ক্রিন স্ট্রেইন, শুষ্কতা নাকি সংক্রমণের কারণে হতে পারে?',
      'দৃষ্টিতে কী পরিবর্তন হলে দ্রুত আবার ডাক্তারের কাছে আসতে হবে?',
    ],
    watchEn: ['Sudden vision loss, severe throbbing pain with nausea, or halos around lights', 'Eye redness/pain while wearing contact lenses'],
    watchBn: ['হঠাৎ চোখে দেখা কমে যাওয়া বা বমিভাবসহ তীব্র ব্যথা', 'কন্ট্যাক্ট লেন্স পরা অবস্থায় চোখ লাল ও ব্যথা হওয়া'],
  },
  skin: {
    en: [
      'Could a new soap, detergent, climate shift, or allergen be triggering this?',
      'Do I need a gentle barrier moisturizer or targeted topical check?',
      'What signs of spreading infection should prompt an earlier return?',
    ],
    bn: [
      'নতুন সাবান, ডিটারজেন্ট, আবহাওয়া বা এলার্জি কি এর কারণ হতে পারে?',
      'এটির জন্য কি মৃদু ময়েশ্চারাইজার নাকি নির্দিষ্ট পরীক্ষা প্রয়োজন?',
      'কোন সংক্রমণের লক্ষণ দেখলে দ্রুত চিকিৎসকের কাছে যেতে হবে?',
    ],
    watchEn: ['Lip/tongue/throat swelling or breathing trouble', 'Fever, rapidly spreading painful blisters, or pus'],
    watchBn: ['ঠোঁট, জিহ্বা বা গলা ফুলে যাওয়া', 'জ্বর বা দ্রুত ছড়ানো ব্যথাযুক্ত ফোস্কা'],
  },
  general: {
    en: [
      'Do these symptoms suggest a viral course or need routine lab work?',
      'How should I monitor fever, hydration, and rest safely?',
      'What warning signs require immediate hospital emergency evaluation?',
    ],
    bn: [
      'এই লক্ষণগুলো কি সাধারণ ভাইরাসজনিত নাকি প্রাথমিক পরীক্ষা প্রয়োজন?',
      'অপেক্ষার সময় জ্বর ও পানি পান কীভাবে পর্যবেক্ষণ করব?',
      'কোন সতর্কতা লক্ষণ দেখলে সাথে সাথে জরুরি বিভাগে যেতে হবে?',
    ],
    watchEn: ['Chest pain/pressure, shortness of breath, confusion, stiff neck, or fainting', 'High fever > 3 days, bleeding, or inability to keep fluids down'],
    watchBn: ['বুকে ব্যথা, শ্বাসকষ্ট, ঘাড় শক্ত হওয়া বা অজ্ঞান হয়ে যাওয়া', '৩ দিনের বেশি তীব্র জ্বর, রক্তপাত বা পানি ধরে রাখতে না পারা'],
  },
}

export function splitAffirmativeAndNegated(text: string): { affirmative: string; negated: string[] } {
  const affirmativeParts: string[] = []
  const negated: string[] = []

  for (const rawClause of text.split(CLAUSE_SPLIT_RE)) {
    let clause = rawClause.trim()
    if (!clause) continue

    const enMatch = EN_NEGATION_RE.exec(clause)
    if (enMatch) {
      const span = enMatch[1]
      for (const rf of RED_FLAG_RULES) {
        if (rf.patterns.some((p) => p.test(span)) && !negated.includes(rf.label)) negated.push(rf.label)
      }
      for (const c of CONCEPT_RULES) {
        if (c.patterns.some((p) => p.test(span)) && !negated.includes(c.concept)) negated.push(c.concept)
      }
      clause = clause.slice(0, enMatch.index).trim()
    }

    const bnMatch = clause ? BN_NEGATION_RE.exec(clause) : null
    if (bnMatch) {
      const span = bnMatch[1]
      for (const rf of RED_FLAG_RULES) {
        if (rf.patterns.some((p) => p.test(span)) && !negated.includes(rf.label)) negated.push(rf.label)
      }
      for (const c of CONCEPT_RULES) {
        if (c.patterns.some((p) => p.test(span)) && !negated.includes(c.concept)) negated.push(c.concept)
      }
      clause = clause.slice(bnMatch.index + bnMatch[0].length).trim()
    }

    if (clause) affirmativeParts.push(clause)
  }

  return { affirmative: affirmativeParts.join(' ; '), negated }
}

export function detectSymptomLanguage(text: string): 'en' | 'bn' | 'mixed' {
  const hasBn = BENGALI_CHAR_RE.test(text)
  const hasLatin = LATIN_CHAR_RE.test(text)
  if (hasBn && hasLatin) return 'mixed'
  if (hasBn) return 'bn'
  const words = text.toLowerCase().match(/[a-z]+/g) ?? []
  if (words.some((word) => BANGLISH_HINTS.has(word))) return 'mixed'
  return 'en'
}

export function detectClientRedFlags(text: string): { triggered: boolean; codes: string[]; labels: string[]; isCrisis: boolean } {
  const { affirmative } = splitAffirmativeAndNegated(text)
  if (!affirmative.trim()) return { triggered: false, codes: [], labels: [], isCrisis: false }
  const codes: string[] = []
  const labels: string[] = []
  for (const rule of RED_FLAG_RULES) {
    if (rule.patterns.some((pattern) => pattern.test(affirmative))) {
      codes.push(rule.code)
      labels.push(rule.label)
    }
  }
  for (const compound of COMPOUND_RED_FLAG_RULES) {
    if (compound.groupA.some((p) => p.test(affirmative)) && compound.groupB.some((p) => p.test(affirmative))) {
      if (!codes.includes(compound.code)) {
        codes.push(compound.code)
        labels.push(compound.label)
      }
    }
  }
  return { triggered: codes.length > 0, codes, labels, isCrisis: codes.includes('self_harm_crisis') }
}

function combineText(transcript: string, answers: readonly IntakeClarifyingAnswer[]) {
  if (!answers.length) return transcript.trim()
  return `${transcript.trim()} ; ${answers.map((a) => `${a.questionLabel}: ${a.answerLabel}`).join(' ; ')}`
}

function extractModifiers(text: string, answers: readonly IntakeClarifyingAnswer[], negated: string[]): IntakeModifiers {
  const durationAnswer = answers.find((a) => a.questionId === 'symptom-duration')
  const duration = durationAnswer?.answerLabel
    ?? DURATION_PATTERNS.find((d) => d.pattern.test(text))?.label
    ?? null

  const severityAnswer = answers.find((a) => a.questionId === 'symptom-severity')
  const promptAns = answers.find((a) => ['contact-lens-pain', 'fever-blisters', 'high-persistent-fever', 'gi-hydration'].includes(a.answerValue))
  const progression = severityAnswer?.answerLabel
    ?? (promptAns ? 'Prompt clinical review advised' : PROGRESSION_PATTERNS.find((p) => p.pattern.test(text))?.label ?? null)

  const contextTags = CONTEXT_TAG_RULES.filter((r) => r.pattern.test(text)).map((r) => r.tag)
  if (answers.some((a) => a.answerValue === 'contact-lens-pain') && !contextTags.includes('Contact lens use')) {
    contextTags.push('Contact lens use')
  }
  if (answers.some((a) => a.answerValue === 'spreading-product') && !contextTags.includes('Possible product/allergen trigger')) {
    contextTags.push('Possible product/allergen trigger')
  }

  return {
    duration,
    progression,
    negatedSymptoms: negated.slice(0, 6),
    contextTags: contextTags.slice(0, 6),
  }
}

export function runMockSymptomIntake(
  payload: SymptomIntakeRequestPayload,
  now = new Date().toISOString(),
): IntakeAnalyzeResponse {
  const combined = combineText(payload.transcript, payload.clarifyingAnswers)
  const { affirmative, negated } = splitAffirmativeAndNegated(combined)
  const detectedLanguage = payload.detectedLanguage ?? detectSymptomLanguage(payload.transcript)
  const modifiers = extractModifiers(combined, payload.clarifyingAnswers, negated)
  const redFlags = detectClientRedFlags(combined)
  const byId = new Map(consultationCategories.map((cat) => [cat.id, cat]))
  const generalCategory = byId.get('general')!

  if (redFlags.triggered) {
    const id = `mock-intake-${Date.now()}`
    const reasoning: IntakeReasoningDetails = {
      clinicalSummaryEn: `Immediate safety gate triggered on verified warning signs: ${redFlags.labels.join(', ')}.`,
      clinicalSummaryBn: `জরুরি সতর্কতা লক্ষণ শনাক্ত হয়েছে: ${redFlags.labels.join(', ')}।`,
      urgencyRationaleEn: redFlags.isCrisis
        ? 'Crisis helpline & immediate safety support protocol activated.'
        : 'Urgent warning criteria matched; immediate in-person emergency evaluation required.',
      urgencyRationaleBn: redFlags.isCrisis
        ? 'সংকট সহায়তা ও জরুরি নিরাপত্তা প্রোটোকল সক্রিয় করা হয়েছে।'
        : 'জরুরি সতর্কতার শর্ত মিলেছে; অবিলম্বে সরাসরি জরুরি চিকিৎসা প্রয়োজন।',
      categoryScores: [],
      modifiers,
      visitPrepQuestionsEn: redFlags.isCrisis
        ? ['Call 999 or Kaan Pete Roi (09612-119911) right away and ask someone trusted to stay with you.']
        : ['Share exact onset time and symptom severity immediately upon arrival at emergency care.'],
      visitPrepQuestionsBn: redFlags.isCrisis
        ? ['এখনই ৯৯৯ বা কান পেতে রই (০৯৬১২-১১৯৯১১)-এ কল করুন এবং বিশ্বস্ত কারো পাশে থাকুন।']
        : ['জরুরি বিভাগে পৌঁছে লক্ষণ শুরুর সময় ও তীব্রতা সাথে সাথে জানান।'],
      watchOutSignsEn: VISIT_PREP.general.watchEn,
      watchOutSignsBn: VISIT_PREP.general.watchBn,
      clarifyingRound: 1,
    }
    const assessment: CompletedAssessment = {
      id,
      status: 'completed',
      startedAt: now,
      completedAt: now,
      answers: [],
      intakeMode: 'safety_escalation',
      inputChannel: payload.inputChannel,
      result: {
        kind: 'mock-navigation',
        category: generalCategory,
        concern: null,
        relevantAnswers: [],
        rule: {
          id: 'safety-urgent-escalation',
          explanation: 'Deterministic red-flag safety gate detected urgent warning signs and escalated immediately.',
        },
      },
      intakeTrace: {
        traceId: `trace-${id}`,
        inputChannel: payload.inputChannel,
        asrModel: payload.asrModel ?? null,
        detectedLanguage,
        userVerifiedTranscript: payload.transcript.trim(),
        extractedSymptoms: redFlags.labels,
        llmModel: 'deterministic-safety-gate',
        promptVersion: 'feature1-v2',
        urgencyFlag: 'urgent_escalation',
        redFlagsTriggered: true,
        redFlags: redFlags.codes,
        uncertaintyLevel: 'low',
        fallbackUsed: false,
        fallbackReason: null,
        explanationEn: redFlags.isCrisis ? CRISIS_EN : URGENT_EN,
        explanationBn: redFlags.isCrisis ? CRISIS_BN : URGENT_BN,
        clarifyingAnswers: payload.clarifyingAnswers,
        reasoning,
      },
    }
    return { status: 'completed', assessment }
  }

  const matchedSymptoms: string[] = []
  const hits: Record<'eye' | 'skin' | 'general', number> = { eye: 0, skin: 0, general: 0 }
  const byCatConcepts: Record<'eye' | 'skin' | 'general', string[]> = { eye: [], skin: [], general: [] }

  for (const rule of CONCEPT_RULES) {
    if (rule.patterns.some((pattern) => pattern.test(affirmative))) {
      if (!matchedSymptoms.includes(rule.concept)) matchedSymptoms.push(rule.concept)
      if (!byCatConcepts[rule.categoryId].includes(rule.concept)) byCatConcepts[rule.categoryId].push(rule.concept)
      hits[rule.categoryId] += rule.weight
    }
  }
  for (const ans of payload.clarifyingAnswers) {
    if (ans.questionId === 'primary-focus-area' && (ans.answerValue === 'eye' || ans.answerValue === 'skin' || ans.answerValue === 'general')) {
      hits[ans.answerValue] += 4
    } else if (ans.questionId === 'eye-warning-check') hits.eye += 2
    else if (ans.questionId === 'skin-systemic-check') hits.skin += 2
    else if (ans.questionId === 'general-systemic-check') hits.general += 2
  }

  const ranked = (Object.entries(hits) as ['eye' | 'skin' | 'general', number][])
    .filter(([, count]) => count > 0)
    .sort((a, b) => b[1] - a[1])

  let categoryId: 'eye' | 'skin' | 'general' = 'general'
  let uncertainty: UncertaintyLevel = 'high'
  if (ranked.length === 1 || (ranked.length > 1 && ranked[0][1] > ranked[1][1])) {
    categoryId = ranked[0][0]
    const lead = ranked[0][1]
    const runner = ranked[1]?.[1] ?? 0
    uncertainty = lead >= 3 || (lead - runner >= 2 && payload.clarifyingAnswers.length > 0) ? 'low' : 'medium'
  }

  const promptTriggers: string[] = []
  if (payload.clarifyingAnswers.some((item) => item.answerValue === 'worsening')) promptTriggers.push('worsening course')
  if (payload.clarifyingAnswers.some((item) => item.answerValue === 'contact-lens-pain')) promptTriggers.push('contact lens pain or light sensitivity')
  if (payload.clarifyingAnswers.some((item) => item.answerValue === 'fever-blisters')) promptTriggers.push('fever or blisters with rash')
  if (payload.clarifyingAnswers.some((item) => item.answerValue === 'high-persistent-fever')) promptTriggers.push('persistent high fever')
  if (payload.clarifyingAnswers.some((item) => item.answerValue === 'gi-hydration')) promptTriggers.push('hydration concern')
  if (modifiers.contextTags.includes('Pregnancy context') || modifiers.contextTags.includes('Pediatric context')) {
    promptTriggers.push('higher-priority patient group')
  }

  const urgencyFlag: IntakeUrgency = promptTriggers.length > 0 ? 'prompt' : 'routine'
  const category = byId.get(categoryId) ?? generalCategory
  const exp = EXPLANATIONS[categoryId]
  const prep = VISIT_PREP[categoryId]

  const categoryScores: CategoryFitScore[] = (['eye', 'skin', 'general'] as const)
    .map((id) => {
      const cat = byId.get(id)!
      const catConcepts = byCatConcepts[id]
      return {
        categoryId: id,
        label: cat.label,
        score: hits[id],
        rationaleEn: catConcepts.length
          ? `Matched signals: ${catConcepts.slice(0, 2).join(', ')}.`
          : id === categoryId && hits[id] === 0
            ? 'Safest general starting point for broad symptoms.'
            : 'No direct category-specific signals detected.',
        rationaleBn: catConcepts.length
          ? `শনাক্তকৃত লক্ষণ: ${catConcepts.slice(0, 2).join(', ')}।`
          : 'সরাসরি কোনো নির্দিষ্ট লক্ষণ শনাক্ত হয়নি।',
      }
    })
    .sort((a, b) => b.score - a.score)

  const roundNum = payload.clarifyingAnswers.length === 0 ? 1 : payload.clarifyingAnswers.length < 3 ? 2 : 3
  const reasoning: IntakeReasoningDetails = {
    clinicalSummaryEn: `Identified ${matchedSymptoms.slice(0, 3).join(', ') || 'general complaint'} with ${uncertainty} ambiguity and routed to ${category.label}.`,
    clinicalSummaryBn: `শনাক্তকৃত লক্ষণ পর্যালোচনায় ${category.label} বিভাগ নির্ধারণ করা হয়েছে।`,
    urgencyRationaleEn: promptTriggers.length
      ? `Prompt in-person evaluation advised (24–48h) due to ${promptTriggers.join('; ')}.`
      : 'No urgent warning signs detected; suitable for a routine scheduled consultation.',
    urgencyRationaleBn: promptTriggers.length
      ? 'দ্রুত সরাসরি চিকিৎসকের পরামর্শ (২৪–৪৮ ঘণ্টার মধ্যে) নেওয়ার পরামর্শ দেওয়া হলো।'
      : 'কোনো জরুরি সতর্কতা লক্ষণ পাওয়া যায়নি; নিয়মিত কনসালটেশনের জন্য উপযুক্ত।',
    categoryScores,
    modifiers,
    visitPrepQuestionsEn: prep.en,
    visitPrepQuestionsBn: prep.bn,
    watchOutSignsEn: prep.watchEn,
    watchOutSignsBn: prep.watchBn,
    clarifyingRound: roundNum,
  }

  const answeredIds = new Set(payload.clarifyingAnswers.map((a) => a.questionId))
  const hasDomain = answeredIds.has('eye-warning-check') || answeredIds.has('skin-systemic-check') || answeredIds.has('general-systemic-check')
  const domainQ = categoryId === 'eye' ? CLARIFYING_EYE : categoryId === 'skin' ? CLARIFYING_SKIN : CLARIFYING_GENERAL

  if (!payload.finalize && payload.clarifyingAnswers.length < 3) {
    const clarifying: ClarifyingQuestion[] = []
    if (payload.clarifyingAnswers.length === 0) {
      if (uncertainty === 'high') clarifying.push(CLARIFYING_AREA)
      if (!modifiers.duration) clarifying.push(CLARIFYING_DURATION)
      if (clarifying.length < 2) clarifying.push(CLARIFYING_IMPACT)
      if (clarifying.length < 2 && !hasDomain) clarifying.push(domainQ)
    } else if (!hasDomain && (uncertainty !== 'low' || payload.clarifyingAnswers.length === 1)) {
      clarifying.push(domainQ)
    }

    if (clarifying.length > 0) {
      return {
        status: 'needs-clarification',
        detectedLanguage,
        extractedSymptoms: matchedSymptoms.length ? matchedSymptoms : ['General symptom description recorded'],
        urgencyFlag,
        redFlagsTriggered: false,
        redFlags: [],
        uncertaintyLevel: uncertainty,
        preliminaryCategory: category,
        clarifyingQuestions: clarifying.slice(0, 2),
        explanationEn: exp.en,
        explanationBn: exp.bn,
        llmModel: 'deterministic-fallback',
        fallbackUsed: true,
        fallbackReason: 'mock_mode',
        reasoning,
      }
    }
  }

  const id = `mock-intake-${Date.now()}`
  const assessment: CompletedAssessment = {
    id,
    status: 'completed',
    startedAt: now,
    completedAt: now,
    answers: [],
    intakeMode: 'deterministic_rule',
    inputChannel: payload.inputChannel,
    result: {
      kind: 'mock-navigation',
      category,
      concern: null,
      relevantAnswers: [],
      rule: {
        id: `ai-${categoryId}-navigation`,
        explanation: `Verified symptom intake mapped to ${category.label} via grounded consultation categories (non-diagnostic mock navigation).`,
      },
    },
    intakeTrace: {
      traceId: `trace-${id}`,
      inputChannel: payload.inputChannel,
      asrModel: payload.asrModel ?? null,
      detectedLanguage,
      userVerifiedTranscript: payload.transcript.trim(),
      extractedSymptoms: matchedSymptoms.length ? matchedSymptoms : ['General symptom description recorded'],
      llmModel: 'deterministic-fallback',
      promptVersion: 'feature1-v2',
      urgencyFlag,
      redFlagsTriggered: false,
      redFlags: [],
      uncertaintyLevel: uncertainty,
      fallbackUsed: true,
      fallbackReason: 'mock_mode',
      explanationEn: exp.en,
      explanationBn: exp.bn,
      clarifyingAnswers: payload.clarifyingAnswers,
      reasoning,
    },
  }
  return { status: 'completed', assessment }
}
