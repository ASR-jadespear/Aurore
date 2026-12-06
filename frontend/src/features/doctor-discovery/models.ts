export type Doctor = { id: string; name: string; initials: string; facilityId: string }
export type Specialty = { id: string; name: string }
export type Facility = { id: string; name: string; district: string }
export type DoctorSpecialty = { doctorId: string; specialtyId: string; role: 'primary' | 'additional' }
export type AvailableSlot = { id: string; doctorId: string; startsAt: string; status: 'available' | 'unavailable' }

export type DoctorDirectory = {
  doctors: readonly Doctor[]
  specialties: readonly Specialty[]
  facilities: readonly Facility[]
  doctorSpecialties: readonly DoctorSpecialty[]
  permittedSpecialtyIds?: readonly string[]
  slots?: readonly AvailableSlot[]
}

export interface DoctorDiscoveryProvider {
  loadDirectory(): Promise<DoctorDirectory>
  findDirectory?(categoryId: string | null, filters: DiscoveryFilters): Promise<DoctorDirectory>
  listSlots(doctorIds: readonly string[], availability?: DiscoveryFilters['availability']): Promise<readonly AvailableSlot[]>
}

export type SlotPreview = { doctor: Doctor; facility: Facility; slot: AvailableSlot }

export type DiscoveryFilters = {
  search: string
  specialtyId: string | null
  district: string | null
  preferredDistrict: string | null
  availability: 'any' | 'next-3-days' | 'next-7-days'
}

export type DoctorMatch = {
  doctor: Doctor
  facility: Facility
  specialties: Specialty[]
  slots: AvailableSlot[]
  score: number
  reasons: { factor: string; points: number; detail: string }[]
}
