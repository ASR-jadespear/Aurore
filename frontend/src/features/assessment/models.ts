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
