import { demoQuestionEngine } from '../assessment/demo-engine'
import type { CompletedAssessment } from '../assessment/models'

function createSampleAssessment(id: string, date: string, values: readonly string[]): CompletedAssessment {
  const start = demoQuestionEngine.start(id, date)
  const session = values.reduce<typeof start | CompletedAssessment>((current, value) => {
    if (current.status === 'completed') throw new Error('Too many answers in demo assessment fixture')
    return demoQuestionEngine.answer(current, current.questionId, value, date)
  }, start)
  if (session.status !== 'completed') throw new Error('Incomplete demo assessment fixture')
  return session
}

export const demoSessions = [
  createSampleAssessment('demo-1', '2026-11-24T09:30:00+06:00', ['general', 'checkup', 'wellness']),
  createSampleAssessment('demo-2', '2026-11-12T14:15:00+06:00', ['eye', 'vision', 'check']),
]

export function assessmentTitle(session: CompletedAssessment) {
  if (session.intakeTrace) {
    if (session.intakeTrace.redFlagsTriggered) return 'Urgent warning escalation'
    const firstSymptom = session.intakeTrace.extractedSymptoms[0]
    if (firstSymptom) return firstSymptom
  }
  const focus = session.result.relevantAnswers[0]
  return focus && focus.value !== 'unsure' ? focus.label : session.result.category.label
}

export function formatDemoDate(date: string, short = false) {
  return new Intl.DateTimeFormat('en', short
    ? { month: 'short', day: 'numeric' }
    : { month: 'short', day: 'numeric', year: 'numeric' },
  ).format(new Date(date))
}
