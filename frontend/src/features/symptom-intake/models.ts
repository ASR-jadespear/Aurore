import type {
  CompletedAssessment,
  ConsultationCategory,
  IntakeClarifyingAnswer,
  IntakeReasoningDetails,
  IntakeUrgency,
  UncertaintyLevel,
} from '@/features/assessment/models'

export type UiLanguage = 'en' | 'bn'

export type AiStatus = {
  medgemmaConfigured: boolean
  medgemmaModel: string | null
  medgemmaCircuitOpen: boolean
  asrConfigured: boolean
  asrCircuitOpen: boolean
  deterministicFallbackReady: true
}

export type AiProbeStatus = {
  medgemmaReachable: boolean
  medgemmaDetail: string
  asrReachable: boolean
  asrDetail: string
  checkedAt: string
}

export type VoiceTranscription = {
  transcript: string
  detectedLanguage: string
  languageProbability: number | null
  durationMs: number
  asrModel: string
}

export type ClarifyingQuestionOption = {
  value: string
  labelEn: string
  labelBn: string
}

export type ClarifyingQuestion = {
  id: string
  promptEn: string
  promptBn: string
  options: readonly ClarifyingQuestionOption[]
}

export type SymptomIntakeRequestPayload = {
  patientId: string
  transcript: string
  inputChannel: 'text' | 'voice_verified'
  asrModel?: string | null
  detectedLanguage?: string | null
  clarifyingAnswers: readonly IntakeClarifyingAnswer[]
  finalize: boolean
}

export type ClarifyingIntakeResponse = {
  status: 'needs-clarification'
  detectedLanguage: string
  extractedSymptoms: readonly string[]
  urgencyFlag: IntakeUrgency
  redFlagsTriggered: boolean
  redFlags: readonly string[]
  uncertaintyLevel: UncertaintyLevel
  preliminaryCategory: ConsultationCategory | null
  clarifyingQuestions: readonly ClarifyingQuestion[]
  explanationEn: string
  explanationBn: string
  llmModel: string | null
  fallbackUsed: boolean
  fallbackReason: string | null
  reasoning?: IntakeReasoningDetails | null
}

export type CompletedIntakeResponse = {
  status: 'completed'
  assessment: CompletedAssessment
}

export type IntakeAnalyzeResponse = ClarifyingIntakeResponse | CompletedIntakeResponse
