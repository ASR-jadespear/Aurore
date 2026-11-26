import { ShieldCheck } from 'lucide-react'
import { NavLink } from 'react-router-dom'

import { Badge } from '@/components/ui/badge'
import { dataMode } from '@/features/demo/api-client'
import { cn } from '@/lib/utils'

import { BrandMark } from './brand-mark'
import { primaryNavigation } from './navigation-data'

type AppSidebarProps = {
  onNavigate?: () => void
}

export function AppSidebar({ onNavigate }: AppSidebarProps) {
  return (
    <div className="flex h-full flex-col overflow-y-auto bg-sidebar px-4 py-5 text-sidebar-foreground">
      <BrandMark className="px-2" />

      <div className="mt-8 px-2 text-[0.7rem] font-semibold tracking-[0.14em] text-muted-foreground uppercase">
        Care workspace
      </div>
      <nav className="mt-3 space-y-1.5" aria-label="Primary navigation">
        {primaryNavigation.map((item) => {
          const Icon = item.icon

          return (
            <NavLink
              key={item.href}
              to={item.href}
              end={item.end}
              onClick={onNavigate}
              className={({ isActive }) =>
                cn(
                  'group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors focus-visible:ring-2 focus-visible:ring-sidebar-ring focus-visible:outline-none',
                  isActive
                    ? 'bg-sidebar-accent text-sidebar-accent-foreground'
                    : 'text-sidebar-foreground hover:bg-muted/75 hover:text-foreground',
                )
              }
            >
              {({ isActive }) => (
                <>
                  <span
                    className={cn(
                      'flex size-9 shrink-0 items-center justify-center rounded-lg transition-colors',
                      isActive
                        ? 'bg-primary text-primary-foreground shadow-sm'
                        : 'bg-muted text-muted-foreground group-hover:bg-card group-hover:text-primary',
                    )}
                  >
                    <Icon className="size-[1.05rem]" aria-hidden="true" />
                  </span>
                  <span className="min-w-0">
                    <span className="block leading-5">{item.label}</span>
                    <span className="block truncate text-xs font-normal text-muted-foreground">
                      {item.description}
                    </span>
                  </span>
                </>
              )}
            </NavLink>
          )
        })}
      </nav>

      <div className="mt-auto space-y-3 pt-6">
        <div className="rounded-2xl border border-primary/10 bg-secondary/70 p-3.5">
          <div className="flex items-start gap-2.5">
            <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg bg-card text-primary shadow-sm">
              <ShieldCheck className="size-4" aria-hidden="true" />
            </span>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-sm font-semibold text-foreground">Demo Mode</p>
                <Badge variant="secondary" className="h-5 border-primary/15 bg-card px-1.5 text-secondary-foreground">v0.1</Badge>
              </div>
              <p className="mt-1 text-xs leading-5 text-muted-foreground">
                {dataMode === 'mock' ? 'Mock data mode. Completed assessments stay in this browser.'
                  : 'Local API mode. Synthetic assessments are stored in PostgreSQL.'}
              </p>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
