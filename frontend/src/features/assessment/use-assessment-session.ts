import { useRef, useState } from 'react'

import { demoQuestionEngine } from './demo-engine'
import type { CompletedAssessment } from './models'
import { QuestionnaireError } from './question-engine'

function newSession() {
  const id = crypto.randomUUID?.() ?? crypto.getRandomValues(new Uint32Array(4)).join('-')
  return demoQuestionEngine.start(id, new Date().toISOString())
}

export function useAssessmentSession(save: (session: CompletedAssessment) => Promise<void>) {
  const [session, setSession] = useState(newSession)
  const [draft, setDraft] = useState<string>()
  const [result, setResult] = useState<CompletedAssessment>()
  const [error, setError] = useState<string>()
  const [saving, setSaving] = useState(false)
  const pending = useRef(false)
  const step = demoQuestionEngine.current(session)
  const selection = draft ?? step.selected

  function select(value: string) {
    setDraft(value)
    setError(undefined)
  }

  function back() {
    setSession(demoQuestionEngine.back(session))
    setDraft(undefined)
    setError(undefined)
  }

  async function advance() {
    if (!selection || pending.current || result) return
    try {
      const next = demoQuestionEngine.answer(session, step.question.id, selection, new Date().toISOString())
      if (next.status === 'in-progress') {
        setSession(next)
        setDraft(undefined)
      } else {
        pending.current = true
        setSaving(true)
        await save(next)
        setResult(next)
      }
      setError(undefined)
    } catch (failure) {
      setError(failure instanceof QuestionnaireError
        ? 'This answer could not be applied. Go back or choose another option.'
        : 'This browser could not save the completed assessment. Your answers are still here. Try again.')
    } finally {
      pending.current = false
      setSaving(false)
    }
  }

  return { step, answers: result?.answers ?? session.answers, selection, result, error, saving, select, back, advance }
}
