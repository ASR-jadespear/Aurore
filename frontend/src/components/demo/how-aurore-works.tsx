import { ChevronDown, ClipboardList, Compass, MessageCircle, Stethoscope } from 'lucide-react'

import { IconTile, Panel } from '@/components/shared/panel'

const steps = [
  { title: 'Concern', icon: MessageCircle, description: 'Choose a fictional concern to start.' },
  { title: 'Questions', icon: ClipboardList, description: 'Your answers determine which question comes next.' },
  { title: 'Consultation Category', icon: Compass, description: 'A demo rule assigns a category you can review.' },
  { title: 'Doctor Matching', icon: Stethoscope, description: 'Explore fictional clinicians and sample availability.' },
]

export function HowAuroreWorks() {
  return (
    <Panel className="p-0 sm:p-0">
      <details className="group">
        <summary className="flex cursor-pointer list-none items-center gap-3 rounded-2xl p-4 focus-visible:outline-2 focus-visible:outline-ring sm:px-6 sm:py-5 [&::-webkit-details-marker]:hidden">
          <IconTile icon={Compass} />
          <span className="min-w-0 grow">
            <span className="block text-lg font-semibold tracking-tight">How Aurore works</span>
            <span className="mt-0.5 block text-sm text-muted-foreground">See how an answer becomes a care pathway.</span>
          </span>
          <ChevronDown aria-hidden="true" className="size-5 shrink-0 text-primary transition-transform group-open:rotate-180 motion-reduce:transition-none" />
        </summary>
        <ol className="grid gap-3 border-t bg-secondary/30 p-4 sm:grid-cols-2 sm:p-6 xl:grid-cols-4">
          {steps.map(({ title, icon, description }) => (
            <li key={title} className="flex gap-3 rounded-xl border bg-card p-3 xl:flex-col">
              <IconTile icon={icon} />
              <div>
                <p className="text-sm font-semibold">{title}</p>
                <p className="mt-1 text-sm leading-5 text-muted-foreground">{description}</p>
              </div>
            </li>
          ))}
        </ol>
      </details>
    </Panel>
  )
}
