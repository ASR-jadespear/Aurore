import { createContext, useContext } from 'react'

import type { CompletedAssessment } from '../assessment/models'
import type { SlotPreview } from '../doctor-discovery/models'

type DemoSession = {
  sessions: CompletedAssessment[]
  historyLoading: boolean
  historyLoadError: boolean
  appointment: SlotPreview | null
  addAssessment: (session: CompletedAssessment) => Promise<void>
  retryHistory: () => void
  resetDemo: () => Promise<void>
  setAppointment: (appointment: SlotPreview | null) => void
}

export const DemoSessionContext = createContext<DemoSession | null>(null)

export function useDemoSession() {
  const session = useContext(DemoSessionContext)
  if (!session) throw new Error('DemoSessionProvider is required')
  return session
}
