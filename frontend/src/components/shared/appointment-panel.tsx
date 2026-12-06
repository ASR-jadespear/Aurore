import { CalendarCheck2, CalendarDays, Clock3, X } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'

import { Feedback } from '@/components/shared/feedback'
import { IconTile, Panel, PanelHeading } from '@/components/shared/panel'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { dataMode } from '@/features/demo/api-client'
import { useDemoSession } from '@/features/demo/session-context'
import { formatSlot } from '@/features/doctor-discovery/slot-format'

export function AppointmentPanel() {
  const { appointment, setAppointment, appointments, appointmentsLoading, cancelBookedAppointment } = useDemoSession()
  const [cancellingId, setCancellingId] = useState<string | null>(null)
  const [cancelError, setCancelError] = useState('')

  const confirmed = appointments.filter((item) => item.status === 'confirmed')

  async function handleCancel(id: string) {
    setCancellingId(id)
    setCancelError('')
    try {
      await cancelBookedAppointment(id)
    } catch (err) {
      setCancelError(err instanceof Error ? err.message : 'Could not cancel this appointment right now.')
    } finally {
      setCancellingId(null)
    }
  }

  return (
    <Panel>
      <IconTile icon={confirmed.length ? CalendarCheck2 : CalendarDays} className="mb-3" />
      <PanelHeading
        title={confirmed.length ? 'Confirmed bookings' : 'Upcoming availability'}
        action={<Badge variant="secondary">{confirmed.length ? `${confirmed.length} active` : 'Synthetic'}</Badge>}
      />

      {appointmentsLoading && <Feedback className="mt-3">Checking bookings…</Feedback>}
      {cancelError && <Feedback tone="error" className="mt-3">{cancelError}</Feedback>}

      {!appointmentsLoading && confirmed.length > 0 && (
        <ul className="mt-4 space-y-3">
          {confirmed.slice(0, 3).map((booking) => (
            <li key={booking.id} className="rounded-xl border border-primary/20 bg-secondary/50 p-3.5">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <p className="text-base font-semibold">{booking.doctor.name}</p>
                  <p className="mt-0.5 text-sm text-muted-foreground">{booking.facility.name} · {booking.facility.district}</p>
                </div>
                <Badge className="h-6">Confirmed</Badge>
              </div>
              <p className="mt-2.5 flex items-center gap-2 text-sm">
                <Clock3 className="size-4 shrink-0 text-primary" aria-hidden="true" />
                {formatSlot(booking.slot.startsAt)} (Dhaka time)
              </p>
              {booking.notes && (
                <p className="mt-1.5 text-xs text-muted-foreground">Note: {booking.notes}</p>
              )}
              <Button
                variant="outline"
                size="sm"
                className="mt-3 h-9 gap-1.5 bg-card"
                disabled={cancellingId === booking.id}
                onClick={() => void handleCancel(booking.id)}
              >
                <X className="size-3.5" aria-hidden="true" />
                {cancellingId === booking.id ? 'Cancelling…' : 'Cancel booking'}
              </Button>
            </li>
          ))}
        </ul>
      )}

      {!appointmentsLoading && !confirmed.length && appointment && (
        <div className="mt-4">
          <p className="text-base font-semibold">{appointment.doctor.name}</p>
          <p className="mt-1 text-sm text-muted-foreground">{appointment.facility.name} · {appointment.facility.district}</p>
          <p className="mt-3 flex items-center gap-2 text-sm"><Clock3 className="size-4 shrink-0 text-primary" aria-hidden="true" /> {formatSlot(appointment.slot.startsAt)} (Dhaka time)</p>
          <p className="mt-3 text-sm text-muted-foreground">Selected slot (not yet confirmed). Confirm from Recommendations.</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button asChild className="h-11 px-4"><Link to="/recommendations">Confirm booking</Link></Button>
            <Button variant="outline" className="h-11 px-4" onClick={() => setAppointment(null)}>Clear</Button>
          </div>
        </div>
      )}

      {!appointmentsLoading && !confirmed.length && !appointment && (
        <>
          <p className="mt-3 text-base leading-6 text-muted-foreground">
            No synthetic appointments booked yet ({dataMode === 'mock' ? 'browser mock mode' : 'saved in PostgreSQL'}).
          </p>
          <Button asChild variant="outline" className="mt-4 h-11 w-fit px-4">
            <Link to="/recommendations">Explore &amp; book slots</Link>
          </Button>
        </>
      )}
    </Panel>
  )
}
