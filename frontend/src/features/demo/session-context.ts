import { createContext, useContext } from 'react'

import type { BookedAppointment } from '../appointments/models'
import type { CompletedAssessment } from '../assessment/models'
import type { SlotPreview } from '../doctor-discovery/models'

type DemoSession = {
  sessions: CompletedAssessment[]
  historyLoading: boolean
  historyLoadError: boolean
  appointment: SlotPreview | null
  appointments: BookedAppointment[]
  appointmentsLoading: boolean
  addAssessment: (session: CompletedAssessment) => Promise<void>
  retryHistory: () => void
  resetDemo: () => Promise<void>
  setAppointment: (appointment: SlotPreview | null) => void
  bookSlot: (selection: SlotPreview, notes?: string) => Promise<BookedAppointment>
  cancelBookedAppointment: (appointmentId: string) => Promise<BookedAppointment>
}

export const DemoSessionContext = createContext<DemoSession | null>(null)

export function useDemoSession() {
  const session = useContext(DemoSessionContext)
  if (!session) throw new Error('DemoSessionProvider is required')
  return session
}
