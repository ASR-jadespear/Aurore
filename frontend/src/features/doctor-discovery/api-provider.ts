import { demoApi } from '@/features/demo/api-client'

import type { AvailableSlot, DiscoveryFilters, DoctorDirectory, DoctorDiscoveryProvider } from './models'

function withinDays(availability: DiscoveryFilters['availability'] = 'any') {
  if (availability === 'next-3-days') return '3'
  if (availability === 'next-7-days') return '7'
  return ''
}

export const apiDoctorProvider: DoctorDiscoveryProvider = {
  loadDirectory: () => demoApi<DoctorDirectory>('/doctors'),
  findDirectory(categoryId, filters) {
    const params = new URLSearchParams()
    if (categoryId) params.set('category_id', categoryId)
    if (filters.specialtyId) params.set('specialty_id', filters.specialtyId)
    if (filters.district) params.set('district', filters.district)
    if (filters.search.trim()) params.set('search', filters.search.trim())
    const days = withinDays(filters.availability)
    if (days) params.set('within_days', days)
    return demoApi<DoctorDirectory>(`/doctors?${params}`)
  },
  async listSlots(doctorIds, availability) {
    const days = withinDays(availability)
    const query = days ? `?within_days=${days}` : ''
    return (await Promise.all(doctorIds.map((id) =>
      demoApi<AvailableSlot[]>(`/doctors/${encodeURIComponent(id)}/slots${query}`),
    ))).flat()
  },
}
