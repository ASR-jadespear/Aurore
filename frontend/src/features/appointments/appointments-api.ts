import { demoApi, demoPatientId } from '@/features/demo/api-client'

import type { BookAppointmentPayload, BookedAppointment } from './models'

const MOCK_APPOINTMENTS_KEY = 'aurore.mock.appointments.v1'

export function listPatientAppointments() {
  return demoApi<BookedAppointment[]>(`/patients/${demoPatientId}/appointments`)
}

export function createAppointment(payload: BookAppointmentPayload) {
  return demoApi<BookedAppointment>('/appointments', payload)
}

export function cancelAppointment(appointmentId: string) {
  return demoApi<BookedAppointment>(`/appointments/${encodeURIComponent(appointmentId)}/cancel`, {})
}

export function loadMockAppointments(): BookedAppointment[] {
  try {
    const raw = window.localStorage.getItem(MOCK_APPOINTMENTS_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? (parsed as BookedAppointment[]) : []
  } catch {
    return []
  }
}

export function saveMockAppointments(appointments: readonly BookedAppointment[]): void {
  try {
    window.localStorage.setItem(MOCK_APPOINTMENTS_KEY, JSON.stringify(appointments))
  } catch {
    // Ignore storage quota issues in standalone mock mode.
  }
}

export function clearMockAppointments(): void {
  try {
    window.localStorage.removeItem(MOCK_APPOINTMENTS_KEY)
  } catch {
    // Ignore storage issues in standalone mock mode.
  }
}
