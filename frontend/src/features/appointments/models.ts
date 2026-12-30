import type { AvailableSlot, Doctor, Facility } from '@/features/doctor-discovery/models'

export type AppointmentStatus = 'confirmed' | 'cancelled'

export type BookedAppointment = {
  id: string
  patientId: string
  status: AppointmentStatus
  doctor: Doctor
  facility: Facility
  slot: AvailableSlot
  sessionId: string | null
  notes: string | null
  bookedAt: string
  cancelledAt: string | null
}

export type BookAppointmentPayload = {
  patientId: string
  doctorId: string
  slotId: string
  sessionId?: string | null
  notes?: string | null
}
