import { CheckCircle2, ClipboardCheck, Mic, PhoneCall } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import { AnswerSummary } from '@/components/assessment/answer-summary'
import { QuestionStep } from '@/components/assessment/question-step'
import { RecommendationExplanation } from '@/components/assessment/recommendation-explanation'
import { SymptomIntakePanel } from '@/components/assessment/symptom-intake-panel'
import { Feedback } from '@/components/shared/feedback'
import { PageHeader } from '@/components/shared/page-header'
import { IconTile, Panel } from '@/components/shared/panel'
import { Button } from '@/components/ui/button'
import { useApiAssessmentSession } from '@/features/assessment/use-api-assessment-session'
import { useAssessmentSession } from '@/features/assessment/use-assessment-session'
import { dataMode } from '@/features/demo/api-client'
import { useDemoSession } from '@/features/demo/session-context'
import { cn } from '@/lib/utils'

type AssessmentMode = 'symptom-intake' | 'guided'

export function AssessmentPage() {
  const [params, setParams] = useSearchParams()
  const initialMode: AssessmentMode = params.get('mode') === 'guided' ? 'guided' : 'symptom-intake'
  const [mode, setMode] = useState<AssessmentMode>(initialMode)

  function switchMode(next: AssessmentMode) {
    setMode(next)
    if (next === 'guided') setParams({ mode: 'guided' }, { replace: true })
    else setParams({}, { replace: true })
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <PageHeader
        eyebrow={mode === 'symptom-intake' ? 'Feature 1 · Voice & symptom intake' : 'Demo questionnaire'}
        title="Health assessment"
        description={mode === 'symptom-intake'
          ? 'Speak or type fictional symptoms in English, বাংলা, or Banglish, verify your transcript, and map to a grounded care category.'
          : 'Try a guided deterministic assessment with sample answers. Please use fictional information.'}
      />

      <div
        role="note"
        aria-label="Emergency and crisis protocol notice"
        className="flex items-start gap-3 rounded-2xl border border-amber-500/35 bg-amber-500/10 px-4 py-3 text-xs leading-5 text-foreground sm:text-sm"
      >
        <PhoneCall className="mt-0.5 size-4 shrink-0 text-amber-700 dark:text-amber-300" aria-hidden="true" />
        <p>
          <strong>Not for emergencies or diagnosis:</strong> If someone has chest pain, difficulty breathing, sudden weakness, heavy bleeding, or self-harm thoughts, call <strong>999</strong> (or Kaan Pete Roi helpline <strong>09612-119911</strong>) or go to the nearest emergency room immediately.
        </p>
      </div>

      <div
        role="tablist"
        aria-label="Assessment intake mode"
        className="inline-flex w-full flex-wrap gap-2 rounded-2xl border bg-card p-1.5 sm:w-auto"
      >
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'symptom-intake'}
          onClick={() => switchMode('symptom-intake')}
          className={cn(
            'inline-flex min-h-11 flex-1 items-center justify-center gap-2 rounded-xl px-4 text-sm font-semibold transition-colors sm:flex-none',
            mode === 'symptom-intake'
              ? 'bg-primary text-primary-foreground shadow-xs'
              : 'text-muted-foreground hover:bg-secondary hover:text-foreground',
          )}
        >
          <Mic className="size-4" aria-hidden="true" /> Voice &amp; Symptom Intake
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'guided'}
          onClick={() => switchMode('guided')}
          className={cn(
            'inline-flex min-h-11 flex-1 items-center justify-center gap-2 rounded-xl px-4 text-sm font-semibold transition-colors sm:flex-none',
            mode === 'guided'
              ? 'bg-primary text-primary-foreground shadow-xs'
              : 'text-muted-foreground hover:bg-secondary hover:text-foreground',
          )}
        >
          <ClipboardCheck className="size-4" aria-hidden="true" /> Guided Questionnaire (v0.1)
        </button>
      </div>

      {mode === 'symptom-intake'
        ? <SymptomIntakePanel />
        : dataMode === 'mock' ? <MockAssessment /> : <ApiAssessment />}
    </div>
  )
}

function MockAssessment() {
  const { addAssessment } = useDemoSession()
  return <AssessmentScreen controller={useAssessmentSession(addAssessment)} />
}

function ApiAssessment() {
  const { addAssessment } = useDemoSession()
  const controller = useApiAssessmentSession(addAssessment)
  return <AssessmentScreen controller={controller} retryStart={controller.retryStart} />
}

function AssessmentScreen({ controller, retryStart }: {
  controller: ReturnType<typeof useAssessmentSession> | ReturnType<typeof useApiAssessmentSession>
  retryStart?: () => void
}) {
  const { step, answers, selection, result, error, saving, select, back, advance } = controller
  const heading = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    const element = heading.current
    if (!element) return
    element.focus({ preventScroll: true })
    const { top } = element.getBoundingClientRect()
    if (top < 88 || top > window.innerHeight - 96) element.scrollIntoView({ block: 'start' })
  }, [step?.question.id, result])

  return (
    <>
      {!step ? (
        <Panel>
          <Feedback tone={error ? 'error' : 'loading'}>{error ?? 'Starting your local demo assessment…'}</Feedback>
          {error && retryStart && <Button className="mt-4 h-11 w-fit px-4" onClick={retryStart}>Try again</Button>}
        </Panel>
      ) : <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.65fr)_minmax(17rem,1fr)]">
        <Panel className="sm:p-7">
          <div className="mb-7 border-b pb-6">
            <div aria-live="polite" className="flex flex-wrap items-center justify-between gap-2 text-sm font-semibold">
              <span className="flex items-center gap-2"><ClipboardCheck className="size-4 text-primary" /> {result ? 'Completed' : `Question ${step.number}`}</span>
              <span className="text-primary">{answers.length} confirmed</span>
            </div>
            <div aria-hidden="true" className="mt-3 flex flex-wrap gap-2">
              {Array.from({ length: result ? answers.length : Math.max(step.number, answers.length) }, (_, index) => (
                <span key={index} className={`h-2 w-8 rounded-full transition-colors ${!result && index === step.number - 1
                  ? 'border border-primary bg-secondary' : index < answers.length ? 'bg-primary' : 'bg-muted'}`} />
              ))}
            </div>
          </div>

          {result ? (
            <div className="demo-step">
              <IconTile icon={CheckCircle2} className="mb-5 size-12" />
              <h2 ref={heading} tabIndex={-1} className="scroll-mt-24 text-2xl font-semibold tracking-tight outline-none">Assessment complete</h2>
              <div className="mt-4 rounded-xl border border-primary/15 bg-secondary px-4 py-3">
                <p className="text-sm font-medium text-secondary-foreground">Mock consultation category</p>
                <p className="mt-1 text-xl font-semibold text-foreground">{result.result.category.label}</p>
              </div>
              <p className="mt-3 text-base leading-7 text-muted-foreground">Saved {dataMode === 'mock' ? 'in this browser' : 'to the local demo database'}. The category is for demo navigation only.</p>
              <RecommendationExplanation result={result.result} />
              <div className="mt-6 flex flex-wrap gap-3">
                <Button asChild className="h-11 px-4"><Link to="/recommendations">View recommendations</Link></Button>
                <Button asChild variant="outline" className="h-11 px-4"><Link to="/history">View history</Link></Button>
              </div>
            </div>
          ) : (
            <>
              <QuestionStep key={step.question.id} question={step.question} selection={selection} disabled={saving}
                onSelect={select} headingRef={heading} />
              {error && <Feedback tone="error" className="mt-5">{error}</Feedback>}
              {saving && <Feedback className="mt-4">Updating your demo assessment…</Feedback>}
              <div className="mt-7 flex items-center justify-between gap-3 border-t pt-5">
                {step.canGoBack ? (
                  <Button variant="outline" className="h-11 px-4" onClick={() => void back()} disabled={saving}>Back</Button>
                ) : (
                  <Button asChild variant="outline" className="h-11 px-4"><Link to="/">Back</Link></Button>
                )}
                <Button className="h-11 px-4" onClick={() => void advance()} disabled={!selection || saving}>
                  {saving ? 'Please wait…' : 'Continue'}
                </Button>
              </div>
            </>
          )}
        </Panel>
        <AnswerSummary answers={answers} />
      </div>}
    </>
  )
}
