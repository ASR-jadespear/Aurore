import { DemoApiError, readApiErrorDetail } from '@/features/demo/api-client'

import type {
  AccessGrantItem,
  AdminOverview,
  AnalyticsReport,
  AuthTokenResponse,
  AuthUser,
  CoreDoctorMatch,
  DoctorWorkspace,
  PatientTimeline,
} from './models'

const TOKEN_STORAGE_KEY = 'aurore.jwt.token.v1'

export function loadStoredToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY)
  } catch {
    return null
  }
}

export function saveStoredToken(token: string | null): void {
  try {
    if (token) window.localStorage.setItem(TOKEN_STORAGE_KEY, token)
    else window.localStorage.removeItem(TOKEN_STORAGE_KEY)
  } catch {
    // Ignore storage errors in restricted environments.
  }
}

async function v2Fetch<T>(path: string, token?: string | null, body?: object): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method: body === undefined ? 'GET' : 'POST',
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: 'no-store',
  })
  if (!response.ok) throw new DemoApiError(response.status, await readApiErrorDetail(response))
  return response.json() as Promise<T>
}

export function loginAccount(email: string, password: string) {
  return v2Fetch<AuthTokenResponse>('/auth/login', null, { email, password })
}

export function registerPatientAccount(payload: {
  email: string
  password: string
  fullName: string
  preferredLanguage: 'en' | 'bn'
  district: string
}) {
  return v2Fetch<AuthTokenResponse>('/auth/register', null, payload)
}

export function fetchCurrentUser(token: string) {
  return v2Fetch<AuthUser>('/auth/me', token)
}

export function fetchVerifiedDoctors(token: string, categoryId?: number, district?: string) {
  const params = new URLSearchParams()
  if (categoryId) params.set('category_id', String(categoryId))
  if (district) params.set('district', district)
  const q = params.toString() ? `?${params}` : ''
  return v2Fetch<CoreDoctorMatch[]>(`/v2/doctors${q}`, token)
}

export function fetchPatientTimeline(token: string) {
  return v2Fetch<PatientTimeline>('/v2/patient/timeline', token)
}

export function reserveCoreSlot(token: string, slotId: string) {
  return v2Fetch<{ status: string; slotId: string }>('/v2/patient/appointments', token, { slotId })
}

export function logPatientDose(token: string, eventId: string, status: 'taken' | 'skipped') {
  return v2Fetch<{ eventId: string; eventStatus: string }>(`/v2/patient/doses/${encodeURIComponent(eventId)}`, token, { status })
}

export function submitPatientObservation(
  token: string,
  payload: { observationType: string; reading: number; unit: string },
) {
  return v2Fetch('/v2/patient/observations', token, { observations: [payload] })
}

export function grantDoctorAccess(token: string, doctorId: string) {
  return v2Fetch<AccessGrantItem>('/v2/patient/grants', token, { doctorId, scope: 'full_records', validDays: 30 })
}

export function revokeDoctorAccess(token: string, grantId: string) {
  return v2Fetch(`/v2/patient/grants/${encodeURIComponent(grantId)}/revoke`, token, {})
}

export function fetchDoctorWorkspace(token: string) {
  return v2Fetch<DoctorWorkspace>('/v2/doctor/workspace', token)
}

export function createDoctorConsultation(token: string, patientId: string, summaryNote: string) {
  return v2Fetch<{ consultationId: string; status: string }>('/v2/doctor/consultations', token, {
    patientId,
    summaryNote,
  })
}

export function finalizeDoctorConsultation(token: string, consultationId: string) {
  return v2Fetch(`/v2/doctor/consultations/${encodeURIComponent(consultationId)}/finalize`, token, {})
}

export function issueDoctorPrescription(
  token: string,
  payload: {
    patientId: string
    consultationId?: string | null
    medicineText: string
    doseAmount: number
    doseUnit: string
    recurrenceCode: 'once_daily' | 'twice_daily' | 'weekdays_only'
    durationDays: number
  },
) {
  return v2Fetch<{ prescriptionId: string; status: string }>('/v2/doctor/prescriptions', token, {
    patientId: payload.patientId,
    consultationId: payload.consultationId ?? null,
    items: [
      {
        medicineText: payload.medicineText,
        doseAmount: payload.doseAmount,
        doseUnit: payload.doseUnit,
        recurrenceCode: payload.recurrenceCode,
        durationDays: payload.durationDays,
      },
    ],
  })
}

export function confirmDoctorPrescription(token: string, prescriptionId: string) {
  return v2Fetch(`/v2/doctor/prescriptions/${encodeURIComponent(prescriptionId)}/confirm`, token, {})
}

export function fetchAdminOverview(token: string) {
  return v2Fetch<AdminOverview>('/v2/admin/overview', token)
}

export function setDoctorVerified(token: string, doctorId: string, verified: boolean) {
  return v2Fetch(`/v2/admin/doctors/${encodeURIComponent(doctorId)}/verify`, token, { verified })
}

export function fetchAnalyticsReport(token: string) {
  return v2Fetch<AnalyticsReport>('/v2/reports/analytics', token)
}
