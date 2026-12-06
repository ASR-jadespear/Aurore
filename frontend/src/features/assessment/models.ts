export type QuestionOption = {
  value: string
  label: string
  detail: string
}

export type Question = {
  id: string
  title: string
  description: string
  options: readonly QuestionOption[]
}

export type QuestionTransition = {
  questionId: string
  optionValue: string
  target: { kind: 'question'; id: string } | { kind: 'result'; id: string }
}

export type ConsultationCategory = {
  id: string
  label: string
  specialty: string
}

export type AssessmentAnswer = {
  questionId: string
  question: string
  value: string
  label: string
}

export type AssessmentResult = {
  kind: 'mock-navigation'
  category: ConsultationCategory
  concern: AssessmentAnswer | null
  relevantAnswers: readonly AssessmentAnswer[]
  rule: { id: string; explanation: string }
}

export type IntakeMode = 'deterministic_rule' | 'medgemma_assisted' | 'safety_escalation'
export type InputChannel = 'form' | 'text' | 'voice_verified'
export type IntakeUrgency = 'routine' | 'prompt' | 'urgent_escalation'
export type UncertaintyLevel = 'low' | 'medium' | 'high'

export type IntakeClarifyingAnswer = {
  questionId: string
  questionLabel: string
  answerValue: string
  answerLabel: string
}

export type CategoryFitScore = {
  categoryId: string
  label: string
  score: number
  rationaleEn: string
  rationaleBn: string
}

export type IntakeModifiers = {
  duration: string | null
  progression: string | null
  negatedSymptoms: readonly string[]
  contextTags: readonly string[]
}

export type IntakeReasoningDetails = {
  clinicalSummaryEn: string
  clinicalSummaryBn: string
  urgencyRationaleEn: string
  urgencyRationaleBn: string
  categoryScores: readonly CategoryFitScore[]
  modifiers: IntakeModifiers
  visitPrepQuestionsEn: readonly string[]
  visitPrepQuestionsBn: readonly string[]
  watchOutSignsEn: readonly string[]
  watchOutSignsBn: readonly string[]
  clarifyingRound: number
}

export type IntakeTraceSummary = {
  traceId: string
  inputChannel: 'text' | 'voice_verified'
  asrModel: string | null
  detectedLanguage: string | null
  userVerifiedTranscript: string
  extractedSymptoms: readonly string[]
  llmModel: string | null
  promptVersion: string
  urgencyFlag: IntakeUrgency
  redFlagsTriggered: boolean
  redFlags: readonly string[]
  uncertaintyLevel: UncertaintyLevel
  fallbackUsed: boolean
  fallbackReason: string | null
  explanationEn: string
  explanationBn: string
  clarifyingAnswers: readonly IntakeClarifyingAnswer[]
  reasoning?: IntakeReasoningDetails | null
}

type SessionRecord = {
  id: string
  startedAt: string
  answers: readonly AssessmentAnswer[]
}

export type ActiveAssessment = SessionRecord & { status: 'in-progress'; questionId: string }
export type CompletedAssessment = SessionRecord & {
  status: 'completed'
  completedAt: string
  result: AssessmentResult
  intakeMode?: IntakeMode
  inputChannel?: InputChannel
  intakeTrace?: IntakeTraceSummary | null
}
export type AssessmentSession = ActiveAssessment | CompletedAssessment

export type ConsultationRule = {
  id: string
  categoryId: string
  when: readonly { questionId: string; optionValues: readonly string[] }[]
  evidenceQuestionIds: readonly string[]
  explanation: string
}

export type QuestionnaireDefinition = {
  firstQuestionId: string
  concernQuestionId: string
  fallbackRuleId: string
  questions: readonly Question[]
  transitions: readonly QuestionTransition[]
  categories: readonly ConsultationCategory[]
  rules: readonly ConsultationRule[]
}
