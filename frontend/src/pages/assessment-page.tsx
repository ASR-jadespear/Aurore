import { CheckCircle2, ClipboardCheck } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { Link } from 'react-router-dom'

import { AnswerSummary } from '@/components/assessment/answer-summary'
import { QuestionStep } from '@/components/assessment/question-step'
import { RecommendationExplanation } from '@/components/assessment/recommendation-explanation'
import { Feedback } from '@/components/shared/feedback'
import { PageHeader } from '@/components/shared/page-header'
import { IconTile, Panel } from '@/components/shared/panel'
import { Button } from '@/components/ui/button'
import { useApiAssessmentSession } from '@/features/assessment/use-api-assessment-session'
import { useAssessmentSession } from '@/features/assessment/use-assessment-session'
import { dataMode } from '@/features/demo/api-client'
import { useDemoSession } from '@/features/demo/session-context'

export function AssessmentPage() {
  return dataMode === 'mock' ? <MockAssessment /> : <ApiAssessment />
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
    <div className="mx-auto max-w-6xl space-y-7">
      <PageHeader
        eyebrow="Demo questionnaire"
        title="Health assessment"
        description="Try a guided assessment with sample answers. Please use fictional information."
      />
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
    </div>
  )
}
