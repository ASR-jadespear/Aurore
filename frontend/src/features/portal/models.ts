export type RoleCode = 'patient' | 'doctor' | 'admin'

export type AuthUser = {
  userId: string
  email: string
  role: RoleCode
  fullName: string
  patientId?: string | null
  doctorId?: string | null
  verified?: boolean | null
  preferredLanguage: 'en' | 'bn'
}

export type AuthTokenResponse = {
  accessToken: string
  tokenType: 'bearer'
  user: AuthUser
}

export type CoreDoctorMatch = {
  doctorId: string
  fullName: string
  initials: string
  verified: boolean
  specialtyName: string
  specialtyRole: string
  facilityId: string
  facilityName: string
  district: string
  matchScore: number
  openSlots: { slotId: string; startsAt: string; endsAt: string }[]
}

export type DueMedicationItem = {
  scheduleId: string
  eventId: string
  medicineText: string
  doseAmount: number | null
  doseUnit: string | null
  recurrenceCode: string
  dueAt: string
  eventStatus: 'planned' | 'taken' | 'skipped' | 'missed'
  takenAt: string | null
}

export type ObservationItem = {
  observationId: string
  observationType: string
  reading: number
  unit: string
  observedAt: string
}

export type ObservationDailySummary = {
  observationType: string
  unit: string
  summaryDate: string
  readingCount: number
  minReading: number
  maxReading: number
  avgReading: number
}

export type AccessGrantItem = {
  grantId: string
  patientId: string
  doctorId: string
  doctorName: string
  scope: string
  grantedAt: string
  validUntil: string | null
  revokedAt: string | null
}

export type PatientTimeline = {
  patientId: string
  fullName: string
  adherencePct: number | null
  consultations: {
    consultationId: string
    doctorName: string
    status: string
    eventAt: string
    documentCount: number
    prescriptionCount: number
    followUpCount: number
  }[]
  appointments: {
    appointmentId: string
    status: string
    bookedAt: string
    startsAt: string
    doctorName: string
    facilityName: string
    district: string
  }[]
  dueMedications: DueMedicationItem[]
  observations: ObservationItem[]
  dailySummaries: ObservationDailySummary[]
  followUps: {
    followUpId: string
    doctorName: string
    dueAt: string
    status: string
    isOverdue: boolean
  }[]
  grants: AccessGrantItem[]
}

export type DoctorWorkspace = {
  doctor: {
    doctorId: string
    fullName: string
    registrationNo: string
    verified: boolean
  }
  sharedPatients: {
    patientId: string
    fullName: string
    district: string | null
    preferredLanguage: string
  }[]
  consultations: {
    consultationId: string
    patientId: string
    status: string
    summaryNote: string | null
    createdAt: string
    finalizedAt: string | null
  }[]
  prescriptions: {
    prescriptionId: string
    patientId: string
    consultationId: string | null
    status: string
    issuedAt: string
    confirmedAt: string | null
  }[]
  sharedObservations: ObservationItem[]
}

export type AdminOverview = {
  doctors: {
    doctorId: string
    fullName: string
    registrationNo: string
    verified: boolean
  }[]
  auditEvents: {
    auditId: number
    entityType: string
    entityId: string
    action: string
    metadata: Record<string, unknown>
    changedAt: string
  }[]
}

export type AnalyticsReport = {
  q06DoctorDistrictRanking: { district: string; doctorName: string; confirmedBookings: number; districtRank: number }[]
  q07Q08MonthlyTrends: { month: string; monthlyCount: number; runningTotal: number; previousMonth: number | null; pctChange: number | null }[]
  q09AdherenceBySchedule: { recurrenceCode: string; totalEvents: number; takenEvents: number; adherencePct: number | null }[]
  q10FacilitySpecialtyRollup: { facilityName: string; specialtyName: string; bookingCount: number }[]
}
