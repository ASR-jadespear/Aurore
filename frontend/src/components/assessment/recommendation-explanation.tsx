import { ChevronDown, Info } from 'lucide-react'

import type { AssessmentResult } from '@/features/assessment/models'

import { AnswerList } from './answer-summary'

export function RecommendationExplanation({ result }: { result: AssessmentResult }) {
  return (
    <details className="group mt-4 rounded-xl border border-primary/15 bg-card/80 p-3">
      <summary className="flex min-h-7 cursor-pointer list-none items-center gap-2 rounded-sm text-sm font-semibold focus-visible:outline-2 focus-visible:outline-primary [&::-webkit-details-marker]:hidden">
        <Info className="size-4 text-primary" aria-hidden="true" /> Why this recommendation?
        <ChevronDown className="ml-auto size-4 text-primary transition-transform group-open:rotate-180 motion-reduce:transition-none" aria-hidden="true" />
      </summary>
      <div className="mt-3 space-y-4 border-t pt-3">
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
      </div>
    </details>
  )
}
