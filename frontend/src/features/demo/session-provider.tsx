import { useEffect, useRef, useState, type ReactNode } from 'react'

import { makeLocalAssessmentRepository, type AssessmentRepository } from '../assessment/assessment-repository'
import type { CompletedAssessment } from '../assessment/models'
import type { SlotPreview } from '../doctor-discovery/models'
import { dataMode, getPatientHistory, resetPatientDemo } from './api-client'
import { demoSessions } from './data'
import { DemoSessionContext } from './session-context'

const localRepository = makeLocalAssessmentRepository(() => window.localStorage)

function mergeSessions(first: CompletedAssessment[], second: CompletedAssessment[]) {
  const byId = new Map([...first, ...second].map((session) => [session.id, session]))
  return [...byId.values()].sort((a, b) => Date.parse(b.completedAt) - Date.parse(a.completedAt))
}

export function DemoSessionProvider({ children, repository = localRepository }: {
  children: ReactNode
  repository?: AssessmentRepository
}) {
  const [saved, setSaved] = useState<CompletedAssessment[]>([])
  const [historyLoading, setHistoryLoading] = useState(true)
  const [historyLoadError, setHistoryLoadError] = useState(false)
  const [appointment, setAppointment] = useState<SlotPreview | null>(null)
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
    return () => { active = false }
  }, [repository, historyAttempt])

  function retryHistory() {
    setHistoryLoading(true)
    setHistoryLoadError(false)
    setHistoryAttempt((attempt) => attempt + 1)
  }

  const sessionGeneration = generation.current
  async function addAssessment(session: CompletedAssessment) {
    if (sessionGeneration !== generation.current) return
    if (dataMode === 'mock') await repository.save(session)
    if (sessionGeneration === generation.current) setSaved((current) => mergeSessions(current, [session]))
  }

  async function resetDemo() {
    const seedHistory = dataMode === 'mock' ? await repository.reset().then(() => []) : await resetPatientDemo()
    generation.current += 1
    setSaved(seedHistory)
    setAppointment(null)
    setHistoryLoading(false)
    setHistoryLoadError(false)
  }

  return (
    <DemoSessionContext.Provider value={{
      sessions: dataMode === 'mock' ? [...saved, ...demoSessions] : saved,
      historyLoading, historyLoadError, appointment, addAssessment, setAppointment, retryHistory, resetDemo,
    }}>
      {children}
    </DemoSessionContext.Provider>
  )
}
