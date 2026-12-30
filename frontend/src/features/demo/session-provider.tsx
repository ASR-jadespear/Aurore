import { useEffect, useRef, useState, type ReactNode } from 'react'

import {
  cancelAppointment,
  clearMockAppointments,
  createAppointment,
  listPatientAppointments,
  loadMockAppointments,
  saveMockAppointments,
} from '../appointments/appointments-api'
import type { BookedAppointment } from '../appointments/models'
import { makeLocalAssessmentRepository, type AssessmentRepository } from '../assessment/assessment-repository'
import type { CompletedAssessment } from '../assessment/models'
import type { SlotPreview } from '../doctor-discovery/models'
import { dataMode, demoPatientId, getPatientHistory, resetPatientDemo } from './api-client'
import { demoSessions } from './data'
import { DemoSessionContext } from './session-context'

const localRepository = makeLocalAssessmentRepository(() => window.localStorage)

function mergeSessions(first: CompletedAssessment[], second: CompletedAssessment[]) {
  const byId = new Map([...first, ...second].map((session) => [session.id, session]))
  return [...byId.values()].sort((a, b) => Date.parse(b.completedAt) - Date.parse(a.completedAt))
}

function mergeAppointments(first: BookedAppointment[], second: BookedAppointment[]) {
  const byId = new Map([...first, ...second].map((item) => [item.id, item]))
  return [...byId.values()].sort((a, b) => Date.parse(b.bookedAt) - Date.parse(a.bookedAt))
}

export function DemoSessionProvider({ children, repository = localRepository }: {
  children: ReactNode
  repository?: AssessmentRepository
}) {
  const [saved, setSaved] = useState<CompletedAssessment[]>([])
  const [historyLoading, setHistoryLoading] = useState(true)
  const [historyLoadError, setHistoryLoadError] = useState(false)
  const [appointment, setAppointment] = useState<SlotPreview | null>(null)
  const [appointments, setAppointments] = useState<BookedAppointment[]>([])
  const [appointmentsLoading, setAppointmentsLoading] = useState(true)
  const [historyAttempt, setHistoryAttempt] = useState(0)
  const generation = useRef(0)

  useEffect(() => {
    let active = true
    const started = generation.current
    const isCurrent = () => active && started === generation.current
    const request = dataMode === 'mock' ? repository.list() : getPatientHistory()
    request.then((stored) => {
      if (isCurrent()) {
        setSaved((current) => mergeSessions(stored, current))
        setHistoryLoadError(false)
      }
    }).catch(() => {
      if (isCurrent()) setHistoryLoadError(true)
    }).finally(() => {
      if (isCurrent()) setHistoryLoading(false)
    })

    const appointmentsRequest = dataMode === 'mock'
      ? Promise.resolve(loadMockAppointments())
      : listPatientAppointments()
    appointmentsRequest.then((stored) => {
      if (isCurrent()) setAppointments(stored)
    }).catch(() => {
      // History error banner already signals API unavailability.
    }).finally(() => {
      if (isCurrent()) setAppointmentsLoading(false)
    })

    return () => { active = false }
  }, [repository, historyAttempt])

  function retryHistory() {
    setHistoryLoading(true)
    setAppointmentsLoading(true)
    setHistoryLoadError(false)
    setHistoryAttempt((attempt) => attempt + 1)
  }

  const allSessions = dataMode === 'mock' ? [...saved, ...demoSessions] : saved
  const sessionGeneration = generation.current

  async function addAssessment(session: CompletedAssessment) {
    if (sessionGeneration !== generation.current) return
    if (dataMode === 'mock') await repository.save(session)
    if (sessionGeneration === generation.current) setSaved((current) => mergeSessions(current, [session]))
  }

  async function bookSlot(selection: SlotPreview, notes?: string): Promise<BookedAppointment> {
    const latestSessionId = allSessions[0]?.id ?? null
    if (dataMode === 'mock') {
      const existing = appointments.find((item) => item.status === 'confirmed' && item.slot.id === selection.slot.id)
      if (existing) throw new Error('This slot has already been booked. Please choose another time.')
      const booked: BookedAppointment = {
        id: `mock-appt-${Date.now()}`,
        patientId: demoPatientId,
        status: 'confirmed',
        doctor: selection.doctor,
        facility: selection.facility,
        slot: selection.slot,
        sessionId: latestSessionId,
        notes: notes?.trim() || null,
        bookedAt: new Date().toISOString(),
        cancelledAt: null,
      }
      setAppointments((current) => {
        const next = mergeAppointments(current, [booked])
        saveMockAppointments(next)
        return next
      })
      setAppointment(null)
      return booked
    }

    const booked = await createAppointment({
      patientId: demoPatientId,
      doctorId: selection.doctor.id,
      slotId: selection.slot.id,
      sessionId: latestSessionId,
      notes: notes?.trim() || null,
    })
    setAppointments((current) => mergeAppointments(current, [booked]))
    setAppointment(null)
    return booked
  }

  async function cancelBookedAppointment(appointmentId: string): Promise<BookedAppointment> {
    if (dataMode === 'mock') {
      const target = appointments.find((item) => item.id === appointmentId)
      if (!target) throw new Error('Appointment not found.')
      const updated: BookedAppointment = {
        ...target,
        status: 'cancelled',
        cancelledAt: new Date().toISOString(),
      }
      setAppointments((current) => {
        const next = current.map((item) => (item.id === appointmentId ? updated : item))
        saveMockAppointments(next)
        return next
      })
      return updated
    }

    const updated = await cancelAppointment(appointmentId)
    setAppointments((current) => current.map((item) => (item.id === appointmentId ? updated : item)))
    return updated
  }

  async function resetDemo() {
    const seedHistory = dataMode === 'mock'
      ? await repository.reset().then(() => {
        clearMockAppointments()
        return []
      })
      : await resetPatientDemo()
    generation.current += 1
    setSaved(seedHistory)
    setAppointment(null)
    setAppointments([])
    setHistoryLoading(false)
    setAppointmentsLoading(false)
    setHistoryLoadError(false)
  }

  return (
    <DemoSessionContext.Provider value={{
      sessions: allSessions,
      historyLoading,
      historyLoadError,
      appointment,
      appointments,
      appointmentsLoading,
      addAssessment,
      setAppointment,
      bookSlot,
      cancelBookedAppointment,
      retryHistory,
      resetDemo,
    }}>
      {children}
    </DemoSessionContext.Provider>
  )
}
