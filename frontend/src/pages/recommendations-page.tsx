import { CalendarDays, Compass, ShieldAlert } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'

import { RecommendationExplanation } from '@/components/assessment/recommendation-explanation'
import { DoctorDirectory } from '@/components/recommendations/doctor-directory'
import { PageHeader } from '@/components/shared/page-header'
import { IconTile, Panel, PanelHeading } from '@/components/shared/panel'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { dataMode } from '@/features/demo/api-client'
import { useDemoSession } from '@/features/demo/session-context'
import { apiDoctorProvider } from '@/features/doctor-discovery/api-provider'
import { createMockDoctorProvider } from '@/features/doctor-discovery/mock-provider'

const provider = dataMode === 'mock' ? createMockDoctorProvider(Date.now()) : apiDoctorProvider

export function RecommendationsPage() {
  const { sessions, historyLoading, historyLoadError } = useDemoSession()
  const [params] = useSearchParams()
  const latest = sessions[0]
  const result = latest?.result
  const browseAll = params.get('browse') === 'all'
  const categoryId = browseAll ? null : result?.category.id ?? null

  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Demo care pathways" title={browseAll ? 'Browse doctors' : 'Doctor recommendations'}
        description={browseAll
          ? 'Explore all specialties in the fictional directory.'
          : 'Explore fictional providers in specialties permitted for your mock consultation category.'}
        actions={<Button asChild variant="outline" className="h-11 px-4"><Link to="/assessment">Start a new assessment</Link></Button>} />
      {latest?.intakeTrace?.redFlagsTriggered && (
        <div role="alert" className="flex items-start gap-3 rounded-2xl border-2 border-destructive/40 bg-destructive/5 p-4 text-sm">
          <ShieldAlert className="mt-0.5 size-5 shrink-0 text-destructive" aria-hidden="true" />
          <div>
            <p className="font-semibold text-destructive">Urgent safety warning from your latest symptom intake</p>
            <p className="mt-1 text-foreground">{latest.intakeTrace.explanationEn}</p>
          </div>
        </div>
      )}
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1.5fr)_minmax(15rem,1fr)]">
        <Panel className="border-primary/15 bg-secondary">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex items-start gap-4">
              <IconTile icon={Compass} className="bg-primary text-white" />
              <div>
                <p className="text-sm font-medium text-secondary-foreground">Mock navigation result</p>
                <h2 className="mt-1 text-xl font-semibold tracking-tight">{result?.category.label ?? 'No consultation category available'}</h2>
                <p className="mt-1 text-sm text-muted-foreground">Demo navigation only, without diagnosis or medical triage.</p>
              </div>
            </div>
            {(!browseAll || result) && <Button asChild variant="outline" className="h-9 bg-card px-3">
              <Link to={browseAll ? '/recommendations' : '/recommendations?browse=all'}>
                {browseAll ? 'View category matches' : 'Browse all specialties'}
              </Link>
            </Button>}
          </div>
          {result ? <RecommendationExplanation result={result} intakeTrace={latest?.intakeTrace} /> :
            <p role="status" className="mt-4 text-sm text-muted-foreground">
              {historyLoading ? 'Loading assessment history…'
                : historyLoadError ? 'Assessment history could not be loaded.'
                  : 'Complete a demo assessment to get category matches.'}
            </p>}
        </Panel>
        <Panel>
          <IconTile icon={CalendarDays} className="mb-3" />
          <PanelHeading title="Atomic slot booking" />
          <p className="mt-2 text-base leading-6 text-muted-foreground">Select any future slot below and confirm to reserve it atomically in PostgreSQL. Conflicting double-bookings are prevented.</p>
          <Badge variant="secondary" className="mt-3">Synthetic schedule</Badge>
        </Panel>
      </div>
      {(browseAll || result) && <DoctorDirectory key={categoryId ?? 'browse'} categoryId={categoryId} provider={provider} />}
    </div>
  )
}
