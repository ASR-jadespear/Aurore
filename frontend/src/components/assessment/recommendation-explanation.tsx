import { ChevronDown, Info } from 'lucide-react'

import type { AssessmentResult, IntakeTraceSummary } from '@/features/assessment/models'
import { Badge } from '@/components/ui/badge'

import { AnswerList } from './answer-summary'

export function RecommendationExplanation({
  result,
  intakeTrace,
}: {
  result: AssessmentResult
  intakeTrace?: IntakeTraceSummary | null
}) {
  return (
    <details className="group mt-4 rounded-xl border border-primary/15 bg-card/80 p-3">
      <summary className="flex min-h-7 cursor-pointer list-none items-center gap-2 rounded-sm text-sm font-semibold focus-visible:outline-2 focus-visible:outline-primary [&::-webkit-details-marker]:hidden">
        <Info className="size-4 text-primary" aria-hidden="true" /> Why this recommendation?
        <ChevronDown className="ml-auto size-4 text-primary transition-transform group-open:rotate-180 motion-reduce:transition-none" aria-hidden="true" />
      </summary>
      <div className="mt-3 space-y-4 border-t pt-3">
        {intakeTrace ? (
          <>
            <div>
              <p className="text-sm font-semibold">Verified symptom summary</p>
              <p className="mt-1 rounded-lg bg-background p-3 text-sm leading-6 text-foreground">
                “{intakeTrace.userVerifiedTranscript}”
              </p>
            </div>
            {intakeTrace.extractedSymptoms.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {intakeTrace.extractedSymptoms.map((symptom) => (
                  <Badge key={symptom} variant="secondary">{symptom}</Badge>
                ))}
              </div>
            )}
            {intakeTrace.clarifyingAnswers.length > 0 && (
              <div>
                <p className="mb-2 text-sm font-semibold">Clarifying answers</p>
                <dl className="space-y-2 text-sm">
                  {intakeTrace.clarifyingAnswers.map((item) => (
                    <div key={item.questionId} className="rounded-lg bg-background px-3 py-2">
                      <dt className="text-xs text-muted-foreground">{item.questionLabel}</dt>
                      <dd className="font-medium text-foreground">{item.answerLabel}</dd>
                    </div>
                  ))}
                </dl>
              </div>
            )}
            <div className="rounded-lg bg-background p-3 text-sm leading-6">
              <p>
                <strong>Rule:</strong> <code>{result.rule.id}</code> · <strong>Engine:</strong>{' '}
                <code>{intakeTrace.llmModel ?? 'deterministic'}</code> · <strong>Urgency:</strong>{' '}
                <code>{intakeTrace.urgencyFlag}</code>
                {intakeTrace.fallbackUsed && <> · <em>Fallback ({intakeTrace.fallbackReason ?? 'active'})</em></>}
              </p>
              <p className="mt-1 text-muted-foreground">{intakeTrace.explanationEn}</p>
              <p className="mt-1 text-muted-foreground">{intakeTrace.explanationBn}</p>
              {intakeTrace.reasoning && (
                <div className="mt-3 space-y-2 border-t pt-2.5 text-xs">
                  <p className="text-foreground">{intakeTrace.reasoning.clinicalSummaryEn}</p>
                  <p className="text-muted-foreground">{intakeTrace.reasoning.urgencyRationaleEn}</p>
                  {intakeTrace.reasoning.modifiers.negatedSymptoms.length > 0 && (
                    <p className="text-primary">
                      <strong>Verified negatives:</strong> denies {intakeTrace.reasoning.modifiers.negatedSymptoms.join(', ')}
                    </p>
                  )}
                  {intakeTrace.reasoning.visitPrepQuestionsEn.length > 0 && (
                    <div>
                      <p className="font-semibold text-foreground">Suggested questions for your visit:</p>
                      <ul className="mt-1 list-disc space-y-0.5 pl-4 text-muted-foreground">
                        {intakeTrace.reasoning.visitPrepQuestionsEn.map((q) => <li key={q}>{q}</li>)}
                      </ul>
                    </div>
                  )}
                </div>
              )}
            </div>
          </>
        ) : (
          <>
            <p className="text-sm"><strong>Selected concern:</strong> {result.concern?.label ?? 'Unspecified'}</p>
            <div>
              <p className="mb-2 text-sm font-semibold">Relevant recorded answers</p>
              {result.relevantAnswers.length ? <AnswerList answers={result.relevantAnswers} />
                : <p className="text-sm text-muted-foreground">No follow-up answers were used.</p>}
            </div>
            <div className="rounded-lg bg-background p-3 text-sm leading-6">
              <p><strong>Rule:</strong> <code>{result.rule.id}</code></p>
              <p className="mt-1 text-muted-foreground">{result.rule.explanation}</p>
            </div>
          </>
        )}
      </div>
    </details>
  )
}
