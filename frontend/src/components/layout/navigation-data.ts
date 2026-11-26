import { ClipboardCheck, Clock3, Compass, LayoutDashboard } from 'lucide-react'

import type { NavigationItem } from '@/types/navigation'

export const primaryNavigation: NavigationItem[] = [
  {
    label: 'Overview',
    description: 'Your care workspace',
    href: '/',
    icon: LayoutDashboard,
    end: true,
  },
  {
    label: 'Assessment',
    description: 'Share what you need',
    href: '/assessment',
    icon: ClipboardCheck,
  },
  {
    label: 'Recommendations',
    description: 'Review care pathways',
    href: '/recommendations',
    icon: Compass,
  },
  {
    label: 'History',
    description: 'Past assessments',
    href: '/history',
    icon: Clock3,
  },
]

export const routeTitles: Record<string, string> = {
  '/': 'Overview',
  '/assessment': 'Assessment',
  '/recommendations': 'Recommendations',
  '/history': 'Assessment history',
}
