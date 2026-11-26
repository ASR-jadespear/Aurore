import { ClipboardList } from 'lucide-react'

import { IconTile, Panel, PanelHeading } from '@/components/shared/panel'
import type { AssessmentAnswer } from '@/features/assessment/models'

export function AnswerList({ answers }: { answers: readonly AssessmentAnswer[] }) {
  return (
    <dl className="divide-y">
      {answers.map((answer) => (
        <div className="py-3 first:pt-0 last:pb-0" key={answer.questionId}>
          <dt className="text-sm text-muted-foreground">{answer.question}</dt>
          <dd className="mt-1 text-sm font-semibold">{answer.label}</dd>
        </div>
      ))}
    </dl>
  )
}

export function AnswerSummary({ answers }: { answers: readonly AssessmentAnswer[] }) {
  return (
    <Panel className="h-fit">
      <IconTile icon={ClipboardList} className="mb-4" />
      <PanelHeading title="Your answer summary" description="Answers appear here after you continue." />
      <div className="mt-5 border-t pt-5" aria-live="polite">
        {answers.length ? (
          <AnswerList answers={answers} />
        ) : (
          <p className="rounded-xl bg-background p-4 text-sm text-muted-foreground">No confirmed answers yet.</p>
        )}
      </div>
    </Panel>
  )
}
