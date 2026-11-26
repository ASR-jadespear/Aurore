import { CalendarDays, Check, ChevronDown, MapPin } from 'lucide-react'

import { Panel } from '@/components/shared/panel'
import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import type { AvailableSlot, DoctorMatch } from '@/features/doctor-discovery/models'
import { formatSlot } from '@/features/doctor-discovery/slot-format'
import { cn } from '@/lib/utils'

type DoctorCardProps = {
  match: DoctorMatch
  selectedSlotId?: string
  onSelect: (slot: AvailableSlot) => void
}

export function DoctorCard({ match, selectedSlotId, onSelect }: DoctorCardProps) {
  const { doctor, facility, specialties, slots, score, reasons } = match
  const selected = slots.some((slot) => slot.id === selectedSlotId)

  return (
    <Panel className={cn('h-full border-t-2 border-t-primary/25 transition-colors', selected && 'border-primary/50')}>
      <div className="flex items-start gap-3">
        <Avatar aria-hidden="true" className="size-12 rounded-2xl after:rounded-2xl">
          <AvatarFallback className="rounded-2xl bg-secondary font-semibold text-secondary-foreground">{doctor.initials}</AvatarFallback>
        </Avatar>
        <div className="min-w-0 flex-1">
          <h3 className="text-lg leading-6 font-semibold tracking-tight sm:text-xl">{doctor.name}</h3>
          <p className="mt-1 text-sm font-medium leading-5 text-secondary-foreground">{specialties.map(({ name }) => name).join(' · ')}</p>
        </div>
        <Badge variant="outline" className="mt-0.5 h-6 text-muted-foreground">Fictional</Badge>
      </div>
      <p className="mt-4 flex items-start gap-2 text-sm leading-6 text-muted-foreground">
        <MapPin className="mt-1 size-4 shrink-0 text-primary" aria-hidden="true" /> {facility.name} · {facility.district}
      </p>
      <details className="group mt-4 rounded-xl border bg-background/70">
        <summary className="flex min-h-11 cursor-pointer list-none flex-wrap items-center gap-2 rounded-xl px-3 py-2 text-sm font-semibold hover:bg-secondary focus-visible:outline-2 focus-visible:outline-primary [&::-webkit-details-marker]:hidden">
          Convenience ranking
          <Badge variant="secondary" className="h-6 px-2">{score} pts</Badge>
          <ChevronDown className="ml-auto size-4 text-primary transition-transform group-open:rotate-180 motion-reduce:transition-none" aria-hidden="true" />
        </summary>
        <dl className="divide-y border-t px-3">
          {reasons.map(({ factor, points, detail }) => (
            <div key={factor} className="py-2">
              <dt className="flex flex-wrap justify-between gap-1 font-semibold"><span>{factor}</span><span>+{points} pts</span></dt>
              <dd className="mt-0.5 text-sm leading-5 text-muted-foreground">{detail}</dd>
            </div>
          ))}
        </dl>
      </details>
      <div className="mt-4 border-t pt-4">
        <p className="flex items-center gap-2 text-sm font-semibold">
          <CalendarDays className="size-4 text-primary" aria-hidden="true" /> Available demo slots
          <span className="font-normal text-muted-foreground">({slots.length})</span>
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          {slots.map((slot) => {
            const isSelected = selectedSlotId === slot.id
            const label = formatSlot(slot.startsAt)
            return (
              <Button key={slot.id} variant="outline"
                className="h-11 bg-card px-3 hover:border-primary/40 hover:bg-secondary"
                aria-pressed={isSelected} aria-label={`${label} with ${doctor.name}`} onClick={() => onSelect(slot)}>
                {isSelected && <Check aria-hidden="true" />}{label}
              </Button>
            )
          })}
        </div>
      </div>
    </Panel>
  )
}
