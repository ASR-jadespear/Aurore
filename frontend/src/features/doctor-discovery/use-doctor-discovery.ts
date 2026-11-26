import { useEffect, useRef, useState } from 'react'

import { discoverDoctors } from './matching'
import type { DiscoveryFilters, DoctorDirectory, DoctorDiscoveryProvider, DoctorMatch } from './models'

type DiscoveryState =
  | { status: 'loading' | 'error'; catalog?: DoctorDirectory }
  | { status: 'ready'; catalog: DoctorDirectory; matches: DoctorMatch[] }

export function useDoctorDiscovery(provider: DoctorDiscoveryProvider, categoryId: string | null, filters: DiscoveryFilters) {
  const cache = useRef<{ provider: DoctorDiscoveryProvider; catalog: DoctorDirectory }>(null)
  const [state, setState] = useState<DiscoveryState>({ status: 'loading' })
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    let active = true

    async function load() {
      let catalog = cache.current?.provider === provider ? cache.current.catalog : undefined
      setState({ status: 'loading', catalog })
      try {
        catalog = provider.findDirectory
          ? await provider.findDirectory(categoryId, filters)
          : catalog ?? await provider.loadDirectory()
        if (!active) return
        cache.current = { provider, catalog }
        const matches = await discoverDoctors(provider, catalog, categoryId, filters, Date.now())
        if (active) setState({ status: 'ready', catalog, matches })
      } catch {
        if (active) setState({ status: 'error', catalog })
      }
    }

    void load()
    return () => { active = false }
  }, [provider, categoryId, filters, revision])

  return { state, refresh: () => setRevision((value) => value + 1) }
}
