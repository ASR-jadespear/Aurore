import { consultationCategories } from '../assessment/demo-questionnaire.ts'
import type { CompletedAssessment, IntakeClarifyingAnswer, IntakeUrgency, UncertaintyLevel } from '../assessment/models.ts'
import type { ClarifyingQuestion, IntakeAnalyzeResponse, SymptomIntakeRequestPayload } from './models.ts'

const BENGALI_CHAR_RE = /[\u0980-\u09FF]/
const LATIN_CHAR_RE = /[A-Za-z]/

const BANGLISH_HINTS = new Set([
  'amar', 'ami', 'betha', 'byatha', 'jor', 'jwor', 'chokh', 'chokhe', 'chulkani',
  'kashi', 'sordi', 'shashkosto', 'din', 'dhore', 'matha', 'buk', 'buke', 'twok', 'jhapsa', 'choshma',
])

const DURATION_HINTS = [
  'day', 'days', 'week', 'weeks', 'month', 'hour', 'today', 'yesterday',
  'din', 'soptaho', 'mash', 'ajke', 'দিন', 'সপ্তাহ', 'মাস', 'আজ',
]

const URGENT_EN =
  'Your description includes urgent warning signs. This prototype cannot provide medical diagnosis or emergency triage. Please seek immediate in-person emergency care (call 999 in Bangladesh or go to the nearest hospital emergency department).'

const URGENT_BN =
  'আপনার বর্ণনায় জরুরি সতর্কতা লক্ষণ রয়েছে। এই প্রোটোটাইপ কোনো চিকিৎসা নির্ণয় বা জরুরি ট্রায়াজ দিতে পারে না। অনুগ্রহ করে অবিলম্বে নিকটস্থ হাসপাতালের জরুরি বিভাগে যান অথবা ৯৯৯-এ কল করুন।'

const RED_FLAG_RULES: readonly { code: string; label: string; patterns: readonly RegExp[] }[] = [
  {
    code: 'chest_pain_or_pressure',
    label: 'Chest pain or pressure',
    patterns: [/\bchest(?:\s+\w+){0,2}\s+(pain|tightness|pressure|heaviness)\b/i, /\bbuk(e|er)?(?:\s+\w+){0,2}\s*(betha|byatha|chap)\b/i, /বুক(ে|ের)?(?:\s+\S+){0,2}\s*(ব্যথা|ব্যাথা|চাপ)/],
  },
  {
    code: 'breathing_distress',
    label: 'Severe breathing difficulty',
    patterns: [/\b(can'?t|cannot|difficulty|trouble)\s+breath(e|ing)\b/i, /\bshortness\s+of\s+breath\b/i, /\b(shash\s*kosto|shashkosto)\b/i, /(শ্বাসকষ্ট|শ্বাস\s*নিতে\s*কষ্ট)/],
  },
  {
    code: 'neuro_or_consciousness_warning',
    label: 'Sudden weakness, fainting, or seizure',
    patterns: [/\b(unconscious|fainted|fainting|seizure|slurred\s+speech|face\s+droop)\b/i, /\b(oggyan|khichuni)\b/i, /(অজ্ঞান|খিঁচুনি|মুখ\s*বেঁকে)/],
  },
  {
    code: 'severe_bleeding_or_trauma',
    label: 'Severe bleeding or vomiting/coughing blood',
    patterns: [/\b(heavy\s+bleeding|vomiting\s+blood|coughing\s+up?\s+blood)\b/i, /\b(rokto\s+bomi)\b/i, /(রক্ত\s*বমি|প্রচুর\s*রক্তপাত)/],
  },
  {
    code: 'sudden_vision_loss_or_eye_trauma',
    label: 'Sudden vision loss or eye chemical injury',
    patterns: [/\bsudden(ly)?\s+(blind|vision\s+loss|lost\s+vision)\b/i, /\b(chemical|acid)\s+in\s+(my\s+)?eye\b/i, /(হঠাৎ\s*চোখে\s*দেখা\s*বন্ধ|চোখে\s*এসিড)/],
  },
]

const CONCEPT_RULES: readonly { concept: string; categoryId: 'eye' | 'skin' | 'general'; patterns: readonly RegExp[] }[] = [
  { concept: 'Blurry or changed vision', categoryId: 'eye', patterns: [/\b(blur(ry|red)?\s*(vision|sight|eye)?|double\s+vision|vision\s+check)\b/i, /\bjhapsa\b/i, /ঝাপসা/] },
  { concept: 'Eyewear or screen eye strain', categoryId: 'eye', patterns: [/\b(glasses|contact\s+lens(es)?|eyewear|eye\s+strain|screens?)\b/i, /\bchoshma\b/i, /চশমা/] },
  { concept: 'Eye redness, dryness, or discomfort', categoryId: 'eye', patterns: [/\b(eye\s+(pain|itch(y|ing)?|red(ness)?|dry(ness)?|discomfort)|dry\s+eyes?|red\s+eye|itchy\s+eyes?)\b/i, /\bchokh(e|er)?\b/i, /চোখ/] },
  { concept: 'Skin rash or bumps', categoryId: 'skin', patterns: [/\b(rash(es)?|hives|bumps|spots|patches)\b/i, /\bfuskuri\b/i, /(র‍্যাশ|ফুসকুড়ি)/] },
  { concept: 'Skin itching or dryness', categoryId: 'skin', patterns: [/\b(itch(y|ing)?\s+skin|dry\s+skin|skin\s+(irritation|allergy|redness)|eczema)\b/i, /\b(chulkani|twok)\b/i, /(চুলকানি|ত্বক|চর্ম)/] },
  { concept: 'Acne or skin routine concern', categoryId: 'skin', patterns: [/\b(acne|pimple(s)?|skin\s+(tone|texture|routine))\b/i, /\bbron\b/i, /ব্রণ/] },
  { concept: 'Fever or chills', categoryId: 'general', patterns: [/\b(fever(ish)?|chills)\b/i, /\bjor\b/i, /জ্বর/] },
  { concept: 'Headache or body ache', categoryId: 'general', patterns: [/\b(headache|body\s+ache|fatigue|tired|weakness)\b/i, /\bmatha\s*(betha|byatha)\b/i, /মাথা\s*(ব্যথা|ব্যাথা)/] },
  { concept: 'Cough, cold, or sore throat', categoryId: 'general', patterns: [/\b(cough|cold|sore\s+throat|runny\s+nose)\b/i, /\b(kashi|sordi)\b/i, /(কাশি|সর্দি)/] },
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

export function detectSymptomLanguage(text: string): 'en' | 'bn' | 'mixed' {
  const hasBn = BENGALI_CHAR_RE.test(text)
  const hasLatin = LATIN_CHAR_RE.test(text)
  if (hasBn && hasLatin) return 'mixed'
  if (hasBn) return 'bn'
  const words = text.toLowerCase().match(/[a-z]+/g) ?? []
  if (words.some((word) => BANGLISH_HINTS.has(word))) return 'mixed'
  return 'en'
}

export function detectClientRedFlags(text: string): { triggered: boolean; codes: string[]; labels: string[] } {
  const codes: string[] = []
  const labels: string[] = []
  for (const rule of RED_FLAG_RULES) {
    if (rule.patterns.some((pattern) => pattern.test(text))) {
      codes.push(rule.code)
      labels.push(rule.label)
    }
  }
  return { triggered: codes.length > 0, codes, labels }
}

function combineText(transcript: string, answers: readonly IntakeClarifyingAnswer[]) {
  if (!answers.length) return transcript.trim()
  return `${transcript.trim()} ${answers.map((a) => `${a.questionLabel}: ${a.answerLabel}`).join(' ')}`
}

export function runMockSymptomIntake(
  payload: SymptomIntakeRequestPayload,
  now = new Date().toISOString(),
): IntakeAnalyzeResponse {
  const combined = combineText(payload.transcript, payload.clarifyingAnswers)
  const detectedLanguage = payload.detectedLanguage ?? detectSymptomLanguage(payload.transcript)
  const redFlags = detectClientRedFlags(combined)
  const byId = new Map(consultationCategories.map((cat) => [cat.id, cat]))
  const generalCategory = byId.get('general')!

  if (redFlags.triggered) {
    const id = `mock-intake-${Date.now()}`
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
        promptVersion: 'feature1-v1',
        urgencyFlag: 'urgent_escalation',
        redFlagsTriggered: true,
        redFlags: redFlags.codes,
        uncertaintyLevel: 'low',
        fallbackUsed: false,
        fallbackReason: null,
        explanationEn: URGENT_EN,
        explanationBn: URGENT_BN,
        clarifyingAnswers: payload.clarifyingAnswers,
      },
    }
    return { status: 'completed', assessment }
  }

  const matchedSymptoms: string[] = []
  const hits: Record<'eye' | 'skin' | 'general', number> = { eye: 0, skin: 0, general: 0 }
  for (const rule of CONCEPT_RULES) {
    if (rule.patterns.some((pattern) => pattern.test(combined))) {
      matchedSymptoms.push(rule.concept)
      hits[rule.categoryId] += 1
    }
  }
  for (const ans of payload.clarifyingAnswers) {
    if (ans.questionId === 'primary-focus-area' && (ans.answerValue === 'eye' || ans.answerValue === 'skin' || ans.answerValue === 'general')) {
      hits[ans.answerValue] += 3
    }
  }

  const ranked = (Object.entries(hits) as ['eye' | 'skin' | 'general', number][])
    .filter(([, count]) => count > 0)
    .sort((a, b) => b[1] - a[1])

  let categoryId: 'eye' | 'skin' | 'general' = 'general'
  let uncertainty: UncertaintyLevel = 'high'
  if (ranked.length === 1 || (ranked.length > 1 && ranked[0][1] > ranked[1][1])) {
    categoryId = ranked[0][0]
    uncertainty = ranked[0][1] >= 2 || payload.clarifyingAnswers.length > 0 ? 'low' : 'medium'
  }

  const urgencyFlag: IntakeUrgency = payload.clarifyingAnswers.some((item) => item.answerValue === 'worsening')
    ? 'prompt'
    : 'routine'
  const category = byId.get(categoryId) ?? generalCategory
  const exp = EXPLANATIONS[categoryId]

  if (!payload.finalize && payload.clarifyingAnswers.length === 0) {
    const lower = combined.toLowerCase()
    const clarifying: ClarifyingQuestion[] = []
    if (uncertainty === 'high') clarifying.push(CLARIFYING_AREA)
    if (!DURATION_HINTS.some((hint) => lower.includes(hint))) clarifying.push(CLARIFYING_DURATION)
    if (clarifying.length < 2) clarifying.push(CLARIFYING_IMPACT)

    return {
      status: 'needs-clarification',
      detectedLanguage,
      extractedSymptoms: matchedSymptoms.length ? matchedSymptoms : ['General symptom description recorded'],
      urgencyFlag,
      redFlagsTriggered: false,
      redFlags: [],
      uncertaintyLevel: uncertainty,
      preliminaryCategory: category,
      clarifyingQuestions: clarifying.slice(0, 3),
      explanationEn: exp.en,
      explanationBn: exp.bn,
      llmModel: 'deterministic-fallback',
      fallbackUsed: true,
      fallbackReason: 'mock_mode',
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
      promptVersion: 'feature1-v1',
      urgencyFlag,
      redFlagsTriggered: false,
      redFlags: [],
      uncertaintyLevel: uncertainty,
      fallbackUsed: true,
      fallbackReason: 'mock_mode',
      explanationEn: exp.en,
      explanationBn: exp.bn,
      clarifyingAnswers: payload.clarifyingAnswers,
    },
  }
  return { status: 'completed', assessment }
}
