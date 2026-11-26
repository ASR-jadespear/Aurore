import { useEffect, useRef, useState } from 'react'

import {
  DemoApiError, getAssessmentQuestion, getAssessmentResult, startAssessment, submitAssessmentAnswer, type ApiQuestion,
} from '@/features/demo/api-client'

import type { CompletedAssessment } from './models'

export function useApiAssessmentSession(recordCompletion: (session: CompletedAssessment) => Promise<void>) {
  const [current, setCurrent] = useState<ApiQuestion>()
  const [result, setResult] = useState<CompletedAssessment>()
  const [draft, setDraft] = useState<string>()
  const [error, setError] = useState<string>()
  const [saving, setSaving] = useState(false)
  const [startAttempt, setStartAttempt] = useState(0)
  const startRequest = useRef<Promise<ApiQuestion> | null>(null)
  const pending = useRef(false)
  const selection = draft ?? current?.selected ?? undefined

  useEffect(() => {
    let active = true
    const request = startRequest.current ??= startAssessment()
    request.then((question) => {
      if (active) setCurrent(question)
    }).catch(() => {
      if (active) setError('Could not start the assessment. Check that the local demo API is running.')
    })
    return () => { active = false }
  }, [startAttempt])

  function retryStart() {
    startRequest.current = null
    setError(undefined)
    setStartAttempt((count) => count + 1)
  }

  function select(value: string) {
    setDraft(value)
    setError(undefined)
  }

  async function complete(session: CompletedAssessment) {
    await recordCompletion(session)
    setResult(session)
  }

  async function back() {
    if (!current || current.number <= 1 || pending.current) return
    pending.current = true
    setSaving(true)
    setError(undefined)
    try {
      setCurrent(await getAssessmentQuestion(current.id, current.answers[current.number - 2].questionId))
      setDraft(undefined)
    } catch {
      setError('Could not load the previous question. Use Back to try again.')
    } finally {
      pending.current = false
      setSaving(false)
    }
  }

  async function advance() {
    if (!current || !selection || pending.current || result) return
    pending.current = true
    setSaving(true)
    setError(undefined)
    try {
      const next = await submitAssessmentAnswer(current, selection)
      if (next.status === 'completed') await complete(next)
      else setCurrent(next)
      setDraft(undefined)
    } catch (failure) {
      if (failure instanceof DemoApiError && failure.status === 409) {
        try {
          const next = await getAssessmentQuestion(current.id)
          setCurrent(next)
          setDraft(undefined)
          setError('The server reloaded the current question. Review your answers before continuing.')
        } catch (reloadError) {
          if (reloadError instanceof DemoApiError && reloadError.status === 409) {
            try {
              await complete(await getAssessmentResult(current.id))
              return
            } catch {
              // An unavailable server will surface the retry message below.
            }
          }
          setError('Could not reload the assessment from the local API. Try again.')
        }
      } else {
        setError('The local API could not confirm the answer. Your selection is still here. Try again.')
      }
    } finally {
      pending.current = false
      setSaving(false)
    }
  }

  return {
    step: current && { question: current.question, number: current.number, canGoBack: current.number > 1 },
    answers: result?.answers ?? current?.answers ?? [],
    selection, result, error, saving, select, back, advance, retryStart,
  }
}
