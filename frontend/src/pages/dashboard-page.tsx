import { Activity, Check, ClipboardCheck, Stethoscope } from 'lucide-react'
import { Link } from 'react-router-dom'

import { HowAuroreWorks } from '@/components/demo/how-aurore-works'
import { ResetDemo } from '@/components/demo/reset-demo'
import { AppointmentPanel } from '@/components/shared/appointment-panel'
import { Feedback } from '@/components/shared/feedback'
import { IconTile, Panel, PanelHeading } from '@/components/shared/panel'
import { Button } from '@/components/ui/button'
import { assessmentTitle, formatDemoDate } from '@/features/demo/data'
import { useDemoSession } from '@/features/demo/session-context'

export function DashboardPage() {
  const { sessions, historyLoading, historyLoadError, retryHistory } = useDemoSession()

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xl font-semibold tracking-tight sm:text-2xl">Welcome, Alex Taylor</p>
        <ResetDemo />
      </div>

      <section className="aurore-hero card-shadow relative isolate overflow-hidden rounded-3xl text-white">
        <div className="relative z-10 max-w-[38rem] px-6 py-8 sm:px-9 sm:py-10 xl:px-11">
          <p className="text-xs font-semibold tracking-[0.16em] text-[#b4e8db] uppercase">Aurore patient workspace</p>
          <h1 className="mt-4 max-w-[16ch] text-balance text-[2.25rem] leading-[1.06] font-semibold tracking-[-0.05em] sm:text-[3.2rem]">Your healthcare journey starts here</h1>
          <p className="mt-4 max-w-[38ch] text-base leading-7 text-[#d4eee8]">Speak or type symptoms in English, বাংলা, or Banglish—or use guided questions—to explore a grounded care category and book fictional doctors.</p>
          <div className="mt-6 flex flex-wrap items-center gap-x-4 gap-y-2">
            <Button asChild size="lg" className="h-12 bg-white px-5 font-semibold text-[#0c625c] hover:bg-[#dff5ee] focus-visible:ring-white">
              <Link to="/assessment"><ClipboardCheck aria-hidden="true" /> Start Symptom Intake</Link>
            </Button>
            <Link to="/assessment?mode=guided" className="text-sm font-medium text-[#d4eee8] underline-offset-4 hover:underline">
              Or try guided questionnaire
            </Link>
          </div>
        </div>
        <div className="aurore-orbit absolute inset-y-0 right-0 hidden w-[44%] overflow-hidden md:block" aria-hidden="true">
          <div className="aurore-orbit-tracks">
            <span className="aurore-orbit-node aurore-orbit-main"><Activity className="size-11" strokeWidth={1.55} /></span>
            <span className="aurore-orbit-node aurore-orbit-top"><ClipboardCheck className="size-6" strokeWidth={1.65} /></span>
            <span className="aurore-orbit-node aurore-orbit-bottom"><Stethoscope className="size-7" strokeWidth={1.65} /></span>
          </div>
        </div>
      </section>

      <HowAuroreWorks />

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1.65fr)_minmax(17rem,1fr)]">
        <Panel>
            <PanelHeading title="Recent assessment activity" action={
              <Button asChild variant="outline" className="h-11 px-4"><Link to="/history">View history</Link></Button>
            } />
            {historyLoading && <Feedback className="mt-4">Loading recent assessments…</Feedback>}
            {historyLoadError && <Feedback tone="error" className="mt-4">
              <p>Assessment history is unavailable.</p>
              <Button variant="outline" className="mt-2 h-10 bg-card px-3 text-foreground" onClick={retryHistory}>Retry history</Button>
            </Feedback>}
            {!historyLoading && !historyLoadError && !sessions.length && <p className="mt-4 text-base text-muted-foreground">Completed demo assessments will appear here.</p>}
            <ul className="mt-3 divide-y">
              {sessions.slice(0, 3).map((session) => (
                <li key={session.id} className="flex flex-wrap items-center gap-3 py-3 last:pb-0">
                  <IconTile icon={Check} />
                  <div className="min-w-0 flex-1">
                    <p className="text-base font-semibold tracking-tight">{assessmentTitle(session)}</p>
                    <p className="mt-0.5 text-sm text-muted-foreground">{session.result.category.label} · Mock result</p>
                  </div>
                  <time className="text-sm text-muted-foreground" dateTime={session.completedAt}>{formatDemoDate(session.completedAt)}</time>
                </li>
              ))}
            </ul>
        </Panel>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-1">
          <Panel className="border-primary/15 bg-secondary">
            <IconTile icon={Stethoscope} className="mb-3 bg-card" />
            <PanelHeading title="Find a doctor" />
            <p className="mt-2 text-base leading-6 text-muted-foreground">Browse fictional providers by specialty or district.</p>
            <Button asChild className="mt-4 h-11 w-fit px-4"><Link to="/recommendations?browse=all">Find a Doctor</Link></Button>
          </Panel>
          <AppointmentPanel />
        </div>
      </div>
    </div>
  )
}
