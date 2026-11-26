import type { LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'

import { Card } from '@/components/ui/card'
import { cn } from '@/lib/utils'

export function Panel({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <Card className={cn('card-shadow gap-0 overflow-visible rounded-2xl border border-border/80 p-5 ring-0 sm:p-6', className)}>
      {children}
    </Card>
  )
}

export function PanelHeading({ title, description, action }: {
  title: string
  description?: string
  action?: ReactNode
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-2">
      <div>
        <h2 className="text-lg font-semibold tracking-[-0.025em]">{title}</h2>
        {description && <p className="mt-1 text-sm leading-6 text-muted-foreground">{description}</p>}
      </div>
      {action}
    </div>
  )
}

export function IconTile({ icon: Icon, className }: { icon: LucideIcon; className?: string }) {
  return (
    <span className={cn('inline-flex size-10 shrink-0 items-center justify-center rounded-xl bg-secondary text-primary', className)}>
      <Icon className="size-5" aria-hidden="true" />
    </span>
  )
}
