import type { AvailableSlot, Doctor, DoctorDirectory, DoctorDiscoveryProvider, DoctorSpecialty } from './models.ts'

const doctors: Doctor[] = [
  { id: 'mina', name: 'Dr. Mina Rayhan', initials: 'MR', facilityId: 'cedarwell' },
  { id: 'sami', name: 'Dr. Sami Noor', initials: 'SN', facilityId: 'northbank' },
  { id: 'leena', name: 'Dr. Leena Karim', initials: 'LK', facilityId: 'cloverline' },
  { id: 'zara', name: 'Dr. Zara Tahmid', initials: 'ZT', facilityId: 'meadowlane' },
  { id: 'maya', name: 'Dr. Maya Rahat', initials: 'MR', facilityId: 'clearfield' },
  { id: 'arif', name: 'Dr. Arif Selim', initials: 'AS', facilityId: 'fieldstone' },
  { id: 'tania', name: 'Dr. Tania Rezwan', initials: 'TR', facilityId: 'northbank' },
  { id: 'fahim', name: 'Dr. Fahim Rayan', initials: 'FR', facilityId: 'meadowlane' },
  { id: 'nura', name: 'Dr. Nura Saif', initials: 'NS', facilityId: 'cloverline' },
  { id: 'imran', name: 'Dr. Imran Zayed', initials: 'IZ', facilityId: 'northbank' },
  { id: 'farah', name: 'Dr. Farah Tahsin', initials: 'FT', facilityId: 'clearfield' },
  { id: 'rafi', name: 'Dr. Rafi Nabil', initials: 'RN', facilityId: 'northbank' },
]

const primarySpecialties: Record<string, string> = {
  mina: 'general-medicine', sami: 'general-medicine', tania: 'general-medicine', fahim: 'general-medicine',
  leena: 'dermatology', zara: 'dermatology', nura: 'dermatology', imran: 'dermatology',
  maya: 'ophthalmology', arif: 'ophthalmology', farah: 'ophthalmology', rafi: 'ophthalmology',
}

const doctorSpecialties: DoctorSpecialty[] = [
  ...doctors.map(({ id }) => ({ doctorId: id, specialtyId: primarySpecialties[id], role: 'primary' as const })),
  { doctorId: 'imran', specialtyId: 'general-medicine', role: 'additional' },
  { doctorId: 'farah', specialtyId: 'general-medicine', role: 'additional' },
]

const directory: DoctorDirectory = {
  doctors,
  doctorSpecialties,
  specialties: [
    { id: 'general-medicine', name: 'General medicine' },
    { id: 'dermatology', name: 'Dermatology' },
    { id: 'ophthalmology', name: 'Ophthalmology' },
  ],
  facilities: [
    { id: 'cedarwell', name: 'Cedarwell Family Clinic', district: 'Dhaka' },
    { id: 'northbank', name: 'Northbank Health Studio', district: 'Narayanganj' },
    { id: 'cloverline', name: 'Cloverline Skin Centre', district: 'Dhaka' },
    { id: 'meadowlane', name: 'Meadowlane Care Clinic', district: 'Gazipur' },
    { id: 'clearfield', name: 'Clearfield Eye Studio', district: 'Dhaka' },
    { id: 'fieldstone', name: 'Fieldstone Eye Clinic', district: 'Gazipur' },
  ],
}

function startsAt(reference: number, days: number, hourUtc: number, minute: number) {
  const date = new Date(reference)
  date.setUTCDate(date.getUTCDate() + days)
  date.setUTCHours(hourUtc, minute, 0, 0)
  return date.toISOString()
}

export function createMockDoctorProvider(reference: number): DoctorDiscoveryProvider {
  const slots: AvailableSlot[] = doctors.flatMap(({ id }, index) => [
    { id: `${id}-morning`, doctorId: id, startsAt: startsAt(reference, 1 + index % 5, 4, 30), status: 'available' },
    { id: `${id}-afternoon`, doctorId: id, startsAt: startsAt(reference, 4 + index % 4, 8, 15), status: 'available' },
    { id: `${id}-late`, doctorId: id, startsAt: startsAt(reference, 10 + index % 5, 10, 0), status: 'available' },
    { id: `${id}-unavailable`, doctorId: id, startsAt: startsAt(reference, 1, 3, 0), status: 'unavailable' },
    { id: `${id}-past`, doctorId: id, startsAt: startsAt(reference, -1, 8, 0), status: 'available' },
  ])

  return {
    async loadDirectory() { return directory },
    async listSlots(doctorIds) {
      const candidates = new Set(doctorIds)
      return slots.filter((slot) => candidates.has(slot.doctorId))
    },
  }
}
