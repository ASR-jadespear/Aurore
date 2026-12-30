import type { AvailableSlot, DiscoveryFilters, DoctorDirectory, DoctorDiscoveryProvider, DoctorMatch, Specialty } from './models.ts'

const categorySpecialties: ReadonlyMap<string, readonly string[]> = new Map([
  ['eye', ['ophthalmology']],
  ['skin', ['dermatology']],
  ['general', ['general-medicine']],
])

const day = 24 * 60 * 60 * 1000
const availabilityLimit: Record<DiscoveryFilters['availability'], number> = {
  any: Infinity, 'next-3-days': 3 * day, 'next-7-days': 7 * day,
}

export const defaultDiscoveryFilters: DiscoveryFilters = {
  search: '', specialtyId: null, district: null, preferredDistrict: null, availability: 'any',
}

export function permittedSpecialties(specialties: readonly Specialty[], categoryId: string | null, serverIds?: readonly string[]) {
  if (serverIds !== undefined) return specialties.filter(({ id }) => serverIds.includes(id))
  if (categoryId === null) return specialties
  const permitted = categorySpecialties.get(categoryId) ?? []
  return specialties.filter(({ id }) => permitted.includes(id))
}

export function isFutureAvailableSlot(slot: AvailableSlot, now: number) {
  const start = Date.parse(slot.startsAt)
  return slot.status === 'available' && Number.isFinite(start) && start > now
}

function compareText(a: string, b: string) {
  return a < b ? -1 : a > b ? 1 : 0
}

export async function discoverDoctors(
  provider: DoctorDiscoveryProvider,
  directory: DoctorDirectory,
  categoryId: string | null,
  filters: DiscoveryFilters,
  now: number,
): Promise<DoctorMatch[]> {
  const permitted = new Set(permittedSpecialties(directory.specialties, categoryId, directory.permittedSpecialtyIds).map(({ id }) => id))
  const facilities = new Map(directory.facilities.map((facility) => [facility.id, facility]))
  const search = filters.search.trim().toLowerCase()

  const candidates = directory.doctors.flatMap((doctor) => {
    const facility = facilities.get(doctor.facilityId)
    if (!facility || (filters.district && filters.district !== facility.district)) return []

    const assignments = directory.doctorSpecialties.filter(({ doctorId }) => doctorId === doctor.id)
    const matching = assignments.filter(({ specialtyId }) => permitted.has(specialtyId) &&
      (!filters.specialtyId || filters.specialtyId === specialtyId))
    if (!matching.length) return []

    const specialties = directory.specialties.filter(({ id }) => assignments.some(({ specialtyId }) => specialtyId === id))
    const searchable = [doctor.name, facility.name, facility.district, ...specialties.map(({ name }) => name)]
    if (!searchable.some((field) => field.toLowerCase().includes(search))) return []

    return [{ doctor, facility, specialties, matching }]
  })

  if (!candidates.length) return []
  const slots = directory.slots !== undefined
    ? directory.slots
    : await provider.listSlots(candidates.map(({ doctor }) => doctor.id), filters.availability)
  const byDoctor = new Map<string, AvailableSlot[]>()
  for (const slot of slots) {
    if (!isFutureAvailableSlot(slot, now) || Date.parse(slot.startsAt) - now > availabilityLimit[filters.availability]) continue
    const doctorSlots = byDoctor.get(slot.doctorId) ?? []
    doctorSlots.push(slot)
    byDoctor.set(slot.doctorId, doctorSlots)
  }

  const results = candidates.flatMap(({ doctor, facility, specialties, matching }) => {
    const available = byDoctor.get(doctor.id)
    if (!available?.length) return []
    available.sort((a, b) => Date.parse(a.startsAt) - Date.parse(b.startsAt) || compareText(a.id, b.id))

    const primary = matching.find(({ role }) => role === 'primary')
    const matchedSpecialty = specialties.find(({ id }) => id === (primary ?? matching[0]).specialtyId)
    const inPreferredDistrict = facility.district === filters.preferredDistrict
    const nearTerm = Date.parse(available[0].startsAt) - now <= 3 * day
    const reasons = [
      {
        factor: 'Specialty suitability',
        points: categoryId === null ? 0 : primary ? 50 : 30,
        detail: categoryId === null ? 'Browsing the directory without an assessment category.'
          : `${matchedSpecialty?.name} is a ${primary ? 'primary' : 'listed additional'} specialty for this doctor and is permitted for the demo category.`,
      },
      {
        factor: 'Availability',
        points: Math.min(available.length * 5, 20) + (nearTerm ? 10 : 0),
        detail: `${available.length} future ${available.length === 1 ? 'slot' : 'slots'} in this view${nearTerm ? ', with the earliest within 3 days' : ''}.`,
      },
      {
        factor: 'Location preference',
        points: inPreferredDistrict ? 20 : 0,
        detail: filters.preferredDistrict
          ? (inPreferredDistrict ? `In preferred district: ${filters.preferredDistrict}.` : `Outside preferred district: ${filters.preferredDistrict}.`)
          : 'No district preference selected.',
      },
    ]
    return [{ doctor, facility, specialties, slots: available, score: reasons.reduce((sum, reason) => sum + reason.points, 0), reasons }]
  })

  return results.sort((a, b) => b.score - a.score ||
    Date.parse(a.slots[0].startsAt) - Date.parse(b.slots[0].startsAt) ||
    compareText(a.doctor.name, b.doctor.name) || compareText(a.doctor.id, b.doctor.id))
}
