import assert from 'node:assert/strict'
import { test } from 'node:test'

import { defaultDiscoveryFilters, discoverDoctors } from '../src/features/doctor-discovery/matching.ts'
import { createMockDoctorProvider } from '../src/features/doctor-discovery/mock-provider.ts'
import type { AvailableSlot, DoctorDirectory, DoctorDiscoveryProvider } from '../src/features/doctor-discovery/models.ts'

const now = Date.parse('2026-11-27T09:00:00.000Z')
const day = 24 * 60 * 60 * 1000

function slot(doctorId: string, id: string, days: number, status: AvailableSlot['status'] = 'available'): AvailableSlot {
  return { id, doctorId, startsAt: new Date(now + days * day).toISOString(), status }
}

const directory: DoctorDirectory = {
  doctors: [
    { id: 'a', name: 'Dr. Asha Demo', initials: 'AD', facilityId: 'lake' },
    { id: 'b', name: 'Dr. Bina Demo', initials: 'BD', facilityId: 'river' },
    { id: 'c', name: 'Dr. Chen Demo', initials: 'CD', facilityId: 'river' },
    { id: 'd', name: 'Dr. Dipa Demo', initials: 'DD', facilityId: 'lake' },
  ],
  facilities: [
    { id: 'lake', name: 'Lakeside Example Clinic', district: 'Dhaka' },
    { id: 'river', name: 'Riverside Example Clinic', district: 'Gazipur' },
  ],
  specialties: [{ id: 'ophthalmology', name: 'Ophthalmology' }, { id: 'dermatology', name: 'Dermatology' }],
  doctorSpecialties: [
    { doctorId: 'a', specialtyId: 'ophthalmology', role: 'primary' },
    { doctorId: 'b', specialtyId: 'ophthalmology', role: 'primary' },
    { doctorId: 'c', specialtyId: 'ophthalmology', role: 'additional' },
    { doctorId: 'd', specialtyId: 'dermatology', role: 'primary' },
  ],
}

function fixture(slots: AvailableSlot[], requested: string[][] = []): DoctorDiscoveryProvider {
  return {
    async loadDirectory() { return directory },
    async listSlots(doctorIds) {
      requested.push([...doctorIds])
      return slots.filter(({ doctorId }) => doctorIds.includes(doctorId))
    },
  }
}

test('the mock provider seeds 12 fictional doctors across three specialties and districts and 36 future slots', async () => {
  const provider = createMockDoctorProvider(now)
  const data = await provider.loadDirectory()
  assert.equal(data.doctors.length, 12)
  assert.equal(data.specialties.length, 3)
  assert.equal(new Set(data.facilities.map(({ district }) => district)).size, 3)
  const matches = await discoverDoctors(provider, data, null, defaultDiscoveryFilters, now)
  assert.equal(matches.length, 12)
  assert.equal(matches.flatMap(({ slots }) => slots).length, 36)
  assert(matches.every(({ slots }) => slots.every(({ startsAt, status }) => Date.parse(startsAt) > now && status === 'available')))
})

test('category, specialty, district, and case-insensitive search narrow the slot query', async () => {
  const requested: string[][] = []
  const provider = fixture([slot('a', 'a1', 2), slot('b', 'b1', 2), slot('d', 'd1', 2)], requested)
  const matches = await discoverDoctors(provider, directory, 'eye', {
    ...defaultDiscoveryFilters, specialtyId: 'ophthalmology', district: 'Dhaka', search: '  LAKESIDE ',
  }, now)
  assert.deepEqual(requested, [['a']])
  assert.deepEqual(matches.map(({ doctor }) => doctor.id), ['a'])

  const browsed = await discoverDoctors(provider, directory, null, {
    ...defaultDiscoveryFilters, specialtyId: 'dermatology', search: 'dipa',
  }, now)
  assert.deepEqual(browsed.map(({ doctor }) => doctor.id), ['d'])
})

test('ranking explains specialty fit, future availability, and preferred district points', async () => {
  const provider = fixture([slot('a', 'a1', 1), slot('a', 'a2', 4), slot('b', 'b1', 6), slot('c', 'c1', 1)])
  const byDefault = await discoverDoctors(provider, directory, 'eye', defaultDiscoveryFilters, now)
  assert.deepEqual(byDefault.map(({ doctor, score }) => [doctor.id, score]), [['a', 70], ['b', 55], ['c', 45]])
  assert.deepEqual(byDefault[0].reasons.map(({ points }) => points), [50, 20, 0])
  assert.match(byDefault[2].reasons[0].detail, /listed additional/)

  const preferred = await discoverDoctors(provider, directory, 'eye', { ...defaultDiscoveryFilters, preferredDistrict: 'Gazipur' }, now)
  assert.deepEqual(preferred.map(({ doctor, score }) => [doctor.id, score]), [['b', 75], ['a', 70], ['c', 65]])
  assert.match(preferred[0].reasons[2].detail, /preferred district: Gazipur/)
})

test('equal scores use earliest slot, then doctor name, regardless of input order', async () => {
  const provider = fixture([slot('b', 'b1', 1), slot('a', 'a1', 1)])
  const reversed = { ...directory, doctors: [...directory.doctors].reverse() }
  const tied = await discoverDoctors(provider, reversed, 'eye', defaultDiscoveryFilters, now)
  assert.deepEqual(tied.map(({ doctor }) => doctor.id), ['a', 'b'])

  const earlier = fixture([slot('a', 'a1', 2), slot('b', 'b1', 1)])
  const chronological = await discoverDoctors(earlier, directory, 'eye', defaultDiscoveryFilters, now)
  assert.deepEqual(chronological.map(({ doctor }) => doctor.id), ['b', 'a'])
})

test('only future available slots are returned, in order and within the requested window', async () => {
  const provider = fixture([
    slot('a', 'late', 8), slot('a', 'in-seven', 7), slot('a', 'in-three', 3), slot('a', 'first', 1),
    slot('a', 'unavailable', 1, 'unavailable'), slot('a', 'past', -1), slot('a', 'now', 0),
    { ...slot('a', 'invalid', 1), startsAt: 'invalid' },
    slot('b', 'unavailable-only', 2, 'unavailable'),
  ])
  for (const [availability, expected] of [
    ['next-3-days', ['first', 'in-three']],
    ['next-7-days', ['first', 'in-three', 'in-seven']],
    ['any', ['first', 'in-three', 'in-seven', 'late']],
  ] as const) {
    const matches = await discoverDoctors(provider, directory, 'eye', { ...defaultDiscoveryFilters, availability }, now)
    assert.deepEqual(matches.map(({ doctor }) => doctor.id), ['a'])
    assert.deepEqual(matches[0].slots.map(({ id }) => id), expected)
  }
})

test('incompatible filters, unknown categories and absent availability return empty results', async () => {
  const requested: string[][] = []
  const provider = fixture([], requested)
  assert.deepEqual(await discoverDoctors(provider, directory, 'eye', {
    ...defaultDiscoveryFilters, specialtyId: 'dermatology',
  }, now), [])
  assert.deepEqual(await discoverDoctors(provider, directory, 'unknown', defaultDiscoveryFilters, now), [])
  assert.deepEqual(await discoverDoctors(provider, directory, 'skin', { ...defaultDiscoveryFilters, search: 'missing' }, now), [])
  assert.deepEqual(requested, [])
  assert.deepEqual(await discoverDoctors(provider, directory, 'skin', defaultDiscoveryFilters, now), [])
  assert.deepEqual(requested, [['d']])
})

test('batched directory slots skip N+1 listSlots HTTP calls', async () => {
  let listSlotsCalls = 0
  const batchedDirectory: DoctorDirectory = {
    ...directory,
    slots: [slot('a', 'batched-a1', 2), slot('a', 'batched-past', -1)],
  }
  const batchedProvider: DoctorDiscoveryProvider = {
    async loadDirectory() { return batchedDirectory },
    async listSlots() {
      listSlotsCalls += 1
      return []
    },
  }
  const matches = await discoverDoctors(batchedProvider, batchedDirectory, 'eye', defaultDiscoveryFilters, now)
  assert.equal(listSlotsCalls, 0)
  assert.deepEqual(matches.map(({ doctor }) => doctor.id), ['a'])
  assert.deepEqual(matches[0].slots.map(({ id }) => id), ['batched-a1'])
})
