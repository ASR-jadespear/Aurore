import { ChevronDown, ClipboardCheck, History } from 'lucide-react'
import { Link } from 'react-router-dom'

import { AnswerList } from '@/components/assessment/answer-summary'
import { AppointmentPanel } from '@/components/shared/appointment-panel'
import { EmptyState } from '@/components/shared/empty-state'
import { Feedback } from '@/components/shared/feedback'
import { PageHeader } from '@/components/shared/page-header'
import { IconTile, Panel } from '@/components/shared/panel'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { dataMode } from '@/features/demo/api-client'
import { assessmentTitle, formatDemoDate } from '@/features/demo/data'
import { useDemoSession } from '@/features/demo/session-context'

export function HistoryPage() {
  const { sessions, historyLoading, historyLoadError, retryHistory } = useDemoSession()

  return (
    <div className="space-y-7">
      <PageHeader
        eyebrow="Fictional patient record"
        title="Assessment history"
        description={`Review Alex’s completed demo assessments saved ${dataMode === 'mock' ? 'in this browser' : 'in the local demo database'}.`}
        actions={<Button asChild className="h-11 px-4"><Link to="/assessment">New assessment</Link></Button>}
      />
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1.7fr)_minmax(17rem,1fr)]">
        <section aria-labelledby="assessment-timeline">
          <h2 className="mb-4 text-xl font-semibold tracking-tight" id="assessment-timeline">Assessment timeline</h2>
          {historyLoading && <Feedback className="mb-4">Loading assessment history…</Feedback>}
          {!historyLoading && !historyLoadError && !sessions.length && <EmptyState icon={History} title="No completed demo assessments"
            description="Your answers and mock category will appear here after you finish a demo assessment."
            action={<Button asChild className="h-11 px-4"><Link to="/assessment">Start an assessment</Link></Button>} />}
          {historyLoadError && (
            <div className="mb-4 space-y-2">
              <Feedback tone="error">
                {dataMode === 'mock' ? 'Browser storage could not be loaded. The sample sessions are shown below.'
                  : 'Assessment history could not be loaded from the local demo API.'}
              </Feedback>
              <Button variant="outline" className="h-11 bg-card px-4" onClick={retryHistory}>Retry history</Button>
            </div>
          )}
          <ol className="space-y-4">
            {sessions.map((session, index) => (
              <li key={session.id} className="relative grid grid-cols-[2.5rem_minmax(0,1fr)] items-start gap-3 sm:gap-4">
                {index < sessions.length - 1 && <span aria-hidden="true" className="absolute top-10 bottom-[-1rem] left-5 w-px bg-border" />}
                <IconTile icon={ClipboardCheck} className={index === 0 ? 'z-10 bg-primary text-white' : 'z-10'} />
                <Panel>
                  <div className="flex flex-wrap justify-between gap-2">
                    <div>
                      <time dateTime={session.completedAt} className="text-sm font-medium text-muted-foreground">{formatDemoDate(session.completedAt)}</time>
                      <h3 className="mt-1.5 text-lg font-semibold tracking-tight">{assessmentTitle(session)}</h3>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {session.intakeTrace?.redFlagsTriggered && (
                        <Badge variant="destructive" className="h-7 px-2.5 text-xs">Urgent escalation</Badge>
                      )}
                      {session.intakeTrace?.inputChannel === 'voice_verified' && (
                        <Badge variant="outline" className="h-7 px-2.5 text-xs">Voice verified</Badge>
                      )}
                      <Badge variant="secondary" className="h-7 px-2.5 text-xs">{session.result.category.label} · Mock result</Badge>
                    </div>
                  </div>
                  <details className="group mt-4 border-t pt-3">
                    <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 rounded-lg px-2 text-sm font-semibold text-secondary-foreground hover:bg-secondary focus-visible:outline-2 focus-visible:outline-primary [&::-webkit-details-marker]:hidden">
                      {session.intakeTrace ? 'Symptom intake summary' : 'Answer summary'}
                      <ChevronDown className="size-4 transition-transform group-open:rotate-180 motion-reduce:transition-none" aria-hidden="true" />
                    </summary>
                    <div className="mt-3 space-y-3 rounded-xl bg-background p-4">
                      {session.intakeTrace ? (
                        <>
                          <p className="text-sm leading-6 text-foreground">
                            <strong>Verified transcript:</strong> “{session.intakeTrace.userVerifiedTranscript}”
                          </p>
                          <p className="text-xs text-muted-foreground">
                            Engine: <code>{session.intakeTrace.llmModel ?? 'deterministic'}</code>
                            {session.intakeTrace.fallbackUsed && ` · Fallback (${session.intakeTrace.fallbackReason ?? 'active'})`}
                          </p>
                          <p className="text-sm text-muted-foreground">{session.intakeTrace.explanationEn}</p>
                          <p className="text-sm text-muted-foreground">{session.intakeTrace.explanationBn}</p>
                        </>
                      ) : (
                        <AnswerList answers={session.answers} />
                      )}
                    </div>
                  </details>
                </Panel>
              </li>
            ))}
          </ol>
        </section>
        <AppointmentPanel />
      </div>
    </div>
  )
}
