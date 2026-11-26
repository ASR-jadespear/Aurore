import type { AssessmentAnswer, AssessmentResult, CompletedAssessment } from './models.ts'

export interface AssessmentRepository {
  list(): Promise<CompletedAssessment[]>
  save(session: CompletedAssessment): Promise<void>
  reset(): Promise<void>
}

export const assessmentStorageKey = 'aurore.demo.assessments.v1'
type AssessmentStorage = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function isAnswer(value: unknown): value is AssessmentAnswer {
  return isRecord(value) && typeof value.questionId === 'string' && typeof value.question === 'string' &&
    typeof value.value === 'string' && typeof value.label === 'string'
}

function isResult(value: unknown): value is AssessmentResult {
  return isRecord(value) && value.kind === 'mock-navigation' &&
    isRecord(value.category) && typeof value.category.id === 'string' &&
    typeof value.category.label === 'string' && typeof value.category.specialty === 'string' &&
    isRecord(value.rule) && typeof value.rule.id === 'string' && typeof value.rule.explanation === 'string' &&
    (value.concern === null || isAnswer(value.concern)) &&
    Array.isArray(value.relevantAnswers) && value.relevantAnswers.every(isAnswer)
}

function isDate(value: unknown): value is string {
  return typeof value === 'string' && Number.isFinite(Date.parse(value))
}

function isCompleted(value: unknown): value is CompletedAssessment {
  return isRecord(value) && typeof value.id === 'string' && value.status === 'completed' &&
    isDate(value.startedAt) && isDate(value.completedAt) && Array.isArray(value.answers) &&
    value.answers.length > 0 && value.answers.every(isAnswer) && isResult(value.result)
}

export function makeLocalAssessmentRepository(getStorage: () => AssessmentStorage): AssessmentRepository {
  function read(storage: AssessmentStorage): CompletedAssessment[] {
    const stored = storage.getItem(assessmentStorageKey)
    if (!stored) return []

    let parsed: unknown
    try {
      parsed = JSON.parse(stored)
    } catch {
      return []
    }

    return Array.isArray(parsed) ? parsed.filter(isCompleted) : []
  }

  return {
    async list() {
      return read(getStorage()).sort((left, right) => Date.parse(right.completedAt) - Date.parse(left.completedAt))
    },
    async save(session) {
      if (!isCompleted(session)) throw new Error('Only complete assessment sessions can be saved')
      const storage = getStorage()
      const sessions = read(storage).filter(({ id }) => id !== session.id)
      storage.setItem(assessmentStorageKey, JSON.stringify([session, ...sessions]))
    },
    async reset() {
      getStorage().removeItem(assessmentStorageKey)
    },
  }
}
