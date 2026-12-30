import { CalendarCheck2, CalendarDays, Search, SearchX } from 'lucide-react'
import { useState } from 'react'

import { EmptyState } from '@/components/shared/empty-state'
import { Feedback } from '@/components/shared/feedback'
import { Panel } from '@/components/shared/panel'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { DemoApiError, dataMode } from '@/features/demo/api-client'
import { useDemoSession } from '@/features/demo/session-context'
import { defaultDiscoveryFilters, isFutureAvailableSlot, permittedSpecialties } from '@/features/doctor-discovery/matching'
import type { AvailableSlot, DiscoveryFilters, DoctorDiscoveryProvider, DoctorMatch } from '@/features/doctor-discovery/models'
import { formatSlot } from '@/features/doctor-discovery/slot-format'
import { useDoctorDiscovery } from '@/features/doctor-discovery/use-doctor-discovery'

import { DirectoryFilter } from './directory-filter'
import { DoctorCard } from './doctor-card'

const availabilityOptions = [
  { value: 'any', label: 'Any future availability' },
  { value: 'next-3-days', label: 'Within 3 days' },
  { value: 'next-7-days', label: 'Within 7 days' },
] satisfies { value: DiscoveryFilters['availability']; label: string }[]

export function DoctorDirectory({ categoryId, provider }: {
  categoryId: string | null
  provider: DoctorDiscoveryProvider
}) {
  const { appointment, setAppointment, appointments, bookSlot } = useDemoSession()
  const [filters, setFilters] = useState(defaultDiscoveryFilters)
  const [slotNotice, setSlotNotice] = useState('')
  const [bookingSuccess, setBookingSuccess] = useState('')
  const [bookingNotes, setBookingNotes] = useState('')
  const [booking, setBooking] = useState(false)
  const { state, refresh } = useDoctorDiscovery(provider, categoryId, filters)
  const hasFilters = Object.keys(defaultDiscoveryFilters).some((field) =>
    filters[field as keyof DiscoveryFilters] !== defaultDiscoveryFilters[field as keyof DiscoveryFilters])
  const specialties = permittedSpecialties(state.catalog?.specialties ?? [], categoryId, state.catalog?.permittedSpecialtyIds)
  const districts = [...new Set(state.catalog?.facilities.map(({ district }) => district))].sort()
    .map((district) => ({ value: district, label: district }))

  const confirmedSlotIds = new Set(
    appointments.filter((item) => item.status === 'confirmed').map((item) => item.slot.id),
  )
  const rawMatches = state.status === 'ready' ? state.matches : []
  const visibleMatches = dataMode === 'mock'
    ? rawMatches
      .map((match) => ({ ...match, slots: match.slots.filter((slot) => !confirmedSlotIds.has(slot.id)) }))
      .filter((match) => match.slots.length > 0)
    : rawMatches

  function updateFilters(change: Partial<DiscoveryFilters>) {
    setFilters((current) => ({ ...current, ...change }))
  }

  function resetFilters() {
    setFilters(defaultDiscoveryFilters)
    setSlotNotice('')
  }

  function selectSlot(match: DoctorMatch, slot: AvailableSlot) {
    setBookingSuccess('')
    if (!isFutureAvailableSlot(slot, Date.now())) {
      if (slot.id === appointment?.slot.id) setAppointment(null)
      setSlotNotice('This demo slot has passed. Choose another time.')
      refresh()
      return
    }
    setSlotNotice('')
    setAppointment(slot.id === appointment?.slot.id ? null : { doctor: match.doctor, facility: match.facility, slot })
  }

  async function confirmBooking() {
    if (!appointment || booking) return
    setBooking(true)
    setSlotNotice('')
    setBookingSuccess('')
    try {
      const booked = await bookSlot(appointment, bookingNotes)
      setBookingNotes('')
      setBookingSuccess(
        `Appointment confirmed with ${booked.doctor.name} for ${formatSlot(booked.slot.startsAt)} (Dhaka time).`,
      )
      refresh()
    } catch (err) {
      if (err instanceof DemoApiError && err.status === 409) {
        setAppointment(null)
        setSlotNotice(err.detail ?? 'That slot was just reserved. Available times have been refreshed.')
        refresh()
      } else {
        setSlotNotice(err instanceof Error ? err.message : 'Could not confirm this slot right now. Please try again.')
      }
    } finally {
      setBooking(false)
    }
  }

  return (
    <section className="space-y-4" aria-labelledby="directory-title">
      <div>
        <h2 id="directory-title" className="text-xl font-semibold tracking-tight">{categoryId === null ? 'Doctor directory' : 'Matching doctors'}</h2>
        <p className="mt-1 max-w-[62ch] text-base leading-7 text-muted-foreground">All providers and slots are fictional. Convenience points reflect specialty fit, availability, and location preference.</p>
      </div>

      <Panel className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        <div className="grid min-w-0 gap-2 sm:col-span-2 xl:col-span-1">
          <Label htmlFor="doctor-search">Search doctors</Label>
          <div className="relative">
            <Search className="pointer-events-none absolute top-3.5 left-3 size-4 text-muted-foreground" aria-hidden="true" />
            <Input id="doctor-search" type="search" maxLength={120} placeholder="Name, clinic, specialty, or district" value={filters.search}
              className="h-11 bg-card pl-9" onChange={(event) => updateFilters({ search: event.currentTarget.value })} />
          </div>
        </div>
        <DirectoryFilter id="specialty" label="Specialty" value={filters.specialtyId ?? 'all'}
          options={[{ value: 'all', label: categoryId === null ? 'All specialties' : 'All permitted specialties' },
            ...specialties.map(({ id, name }) => ({ value: id, label: name }))]} disabled={!state.catalog}
          onChange={(value) => updateFilters({ specialtyId: value === 'all' ? null : value })} />
        <DirectoryFilter id="district" label="District" value={filters.district ?? 'all'}
          options={[{ value: 'all', label: 'All districts' }, ...districts]} disabled={!state.catalog}
          onChange={(value) => updateFilters({ district: value === 'all' ? null : value })} />
        <DirectoryFilter id="availability" label="Availability" value={filters.availability} options={availabilityOptions}
          onChange={(value) => {
            const option = availabilityOptions.find((item) => item.value === value)
            if (option) updateFilters({ availability: option.value })
          }} />
        <DirectoryFilter id="preferred-district" label="Preferred district" value={filters.preferredDistrict ?? 'none'}
          options={[{ value: 'none', label: 'No preference' }, ...districts]} disabled={!state.catalog}
          onChange={(value) => updateFilters({ preferredDistrict: value === 'none' ? null : value })} />
        <div className="flex items-end">
          <Button variant="outline" className="h-11 w-full px-4 sm:w-auto" disabled={!hasFilters} onClick={resetFilters}>Reset filters</Button>
        </div>
      </Panel>

      <div aria-live="polite" className="space-y-3">
        {slotNotice && <Feedback tone="error">{slotNotice}</Feedback>}
        {bookingSuccess && (
          <div role="status" className="flex items-start gap-3 rounded-xl border border-primary/30 bg-secondary px-4 py-3 text-sm font-medium text-secondary-foreground">
            <CalendarCheck2 className="mt-0.5 size-5 shrink-0 text-primary" aria-hidden="true" />
            <p>{bookingSuccess}</p>
          </div>
        )}
        {appointment && (
          <div className="space-y-3 rounded-2xl border border-primary/25 bg-secondary px-4 py-4 text-sm text-secondary-foreground">
            <div className="flex flex-wrap items-start gap-3">
              <CalendarDays className="mt-0.5 size-5 shrink-0 text-primary" aria-hidden="true" />
              <div className="min-w-0 flex-1">
                <p><strong>Selected slot:</strong> {appointment.doctor.name} · {formatSlot(appointment.slot.startsAt)} (Dhaka time)</p>
                <p className="mt-0.5 text-xs text-muted-foreground">{appointment.facility.name} · {appointment.facility.district} · Atomic synthetic reservation</p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Input
                type="text"
                maxLength={280}
                value={bookingNotes}
                disabled={booking}
                aria-label="Optional visit note"
                placeholder="Optional note for this synthetic visit (e.g., screen eye strain)"
                onChange={(event) => setBookingNotes(event.currentTarget.value)}
                className="h-11 min-w-0 flex-1 bg-card"
              />
              <Button className="h-11 px-5" disabled={booking} onClick={() => void confirmBooking()}>
                {booking ? 'Booking…' : 'Confirm booking'}
              </Button>
              <Button variant="outline" className="h-11 bg-card" disabled={booking} onClick={() => setAppointment(null)}>
                Cancel
              </Button>
            </div>
          </div>
        )}
      </div>

      {state.status === 'loading' && <Feedback>Checking demo availability…</Feedback>}
      {state.status === 'error' && (
        <Panel>
          <Feedback tone="error">
            <p className="font-semibold">The demo directory could not be loaded.</p>
            <p>Your filters are still here. Check the local API and try again.</p>
          </Feedback>
          <Button variant="outline" className="mt-3 h-11 w-fit px-4" onClick={refresh}>Try again</Button>
        </Panel>
      )}
      {state.status === 'ready' && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p role="status" className="text-sm font-medium text-muted-foreground">{visibleMatches.length} {visibleMatches.length === 1 ? 'provider' : 'providers'}</p>
            {visibleMatches.length > 0 && <p className="text-sm text-muted-foreground">Sorted by convenience points · Times shown in Dhaka time</p>}
          </div>
          {visibleMatches.length ? (
            <ul className="grid items-start gap-4 md:grid-cols-2">
              {visibleMatches.map((match) => (
                <li key={match.doctor.id} className="min-w-0">
                  <DoctorCard match={match} selectedSlotId={appointment?.slot.id} onSelect={(slot) => selectSlot(match, slot)} />
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState icon={SearchX} title="No providers match these filters"
              description={hasFilters ? 'Try a different district, name, or availability window.' : 'There are no upcoming demo slots for this view. Try again after refreshing the demo schedule.'}
              action={hasFilters && <Button className="h-11 px-4" onClick={resetFilters}>Show all matching providers</Button>} />
          )}
        </>
      )}
    </section>
  )
}
