import { CalendarDays, Clock3 } from 'lucide-react'
import { Link } from 'react-router-dom'

import { IconTile, Panel, PanelHeading } from '@/components/shared/panel'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { useDemoSession } from '@/features/demo/session-context'
import { formatSlot } from '@/features/doctor-discovery/slot-format'

export function AppointmentPanel() {
  const { appointment, setAppointment } = useDemoSession()

  return (
    <Panel>
      <IconTile icon={CalendarDays} className="mb-3" />
      <PanelHeading title="Selected availability" action={<Badge variant="secondary">Demo only</Badge>} />
      {appointment ? (
        <div className="mt-4">
          <p className="text-base font-semibold">{appointment.doctor.name}</p>
          <p className="mt-1 text-sm text-muted-foreground">{appointment.facility.name} · {appointment.facility.district}</p>
          <p className="mt-3 flex items-center gap-2 text-sm"><Clock3 className="size-4 shrink-0 text-primary" aria-hidden="true" /> {formatSlot(appointment.slot.startsAt)} (Dhaka time)</p>
          <p className="mt-3 text-sm text-muted-foreground">Preview only. No appointment was booked.</p>
          <Button variant="outline" className="mt-4 h-11 px-4" onClick={() => setAppointment(null)}>Clear selection</Button>
        </div>
      ) : (
        <>
          <p className="mt-3 text-base leading-6 text-muted-foreground">No demo slot selected.</p>
          <Button asChild variant="outline" className="mt-4 h-11 w-fit px-4">
            <Link to="/recommendations">Explore demo slots</Link>
          </Button>
        </>
      )}
    </Panel>
  )
}
