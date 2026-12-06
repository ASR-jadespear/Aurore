import type { AssessmentAnswer, CompletedAssessment, Question } from '@/features/assessment/models'

export const dataMode = import.meta.env.VITE_AURORE_DATA_MODE === 'mock' ? 'mock' : 'api'
export const demoPatientId = 'demo-alex'

export class DemoApiError extends Error {
  readonly status: number
  readonly detail?: string

  constructor(status: number, detail?: string) {
    super(detail || `The local demo API returned HTTP ${status}.`)
    this.status = status
    this.detail = detail
  }
}

export async function readApiErrorDetail(response: Response): Promise<string | undefined> {
  try {
    const body = (await response.json()) as { detail?: unknown }
    if (typeof body?.detail === 'string' && body.detail.trim()) return body.detail.trim()
  } catch {
    // Non-JSON error bodies fall back to status code message.
  }
  return undefined
}

export async function demoApi<T>(path: string, body?: object): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method: body === undefined ? 'GET' : 'POST',
    headers: {
      'X-Aurore-Demo': 'local',
      ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: 'no-store',
  })
  if (!response.ok) throw new DemoApiError(response.status, await readApiErrorDetail(response))
  return response.json() as Promise<T>
}

export type ApiQuestion = {
  status: 'in-progress'
  id: string
  revision: number
  question: Question
  number: number
  selected: string | null
  answers: readonly AssessmentAnswer[]
}

export function startAssessment() {
  return demoApi<ApiQuestion>('/assessments', { patientId: demoPatientId })
}

export function getAssessmentQuestion(id: string, questionId?: string) {
  const query = questionId ? `?${new URLSearchParams({ question_id: questionId })}` : ''
  return demoApi<ApiQuestion>(`/assessments/${encodeURIComponent(id)}/next-question${query}`)
}

export function submitAssessmentAnswer(session: ApiQuestion, optionValue: string) {
  return demoApi<ApiQuestion | CompletedAssessment>(`/assessments/${encodeURIComponent(session.id)}/answers`, {
    questionId: session.question.id, optionValue, revision: session.revision,
  })
}

export function getAssessmentResult(id: string) {
  return demoApi<CompletedAssessment>(`/assessments/${encodeURIComponent(id)}/result`)
}

export function getPatientHistory() {
  return demoApi<CompletedAssessment[]>(`/patients/${demoPatientId}/history`)
}

export function resetPatientDemo() {
  return demoApi<CompletedAssessment[]>(`/patients/${demoPatientId}/reset-demo`, {})
}
