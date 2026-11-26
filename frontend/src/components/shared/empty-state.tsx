import type { LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'

import { Card, CardContent } from '@/components/ui/card'
import { cn } from '@/lib/utils'

type EmptyStateProps = {
  icon: LucideIcon
  title: string
  description: string
  action?: ReactNode
  note?: string
  className?: string
}

export function EmptyState({ icon: Icon, title, description, action, note, className }: EmptyStateProps) {
  return (
    <Card className={cn('card-shadow border-border/80 py-0 ring-0', className)}>
      <CardContent className="flex min-h-[15rem] flex-col items-center justify-center px-6 py-9 text-center sm:px-10">
        <span className="flex size-14 items-center justify-center rounded-2xl bg-secondary text-primary ring-8 ring-secondary/40">
          <Icon className="size-6" aria-hidden="true" />
        </span>
        <h2 className="mt-5 text-balance text-xl font-semibold tracking-[-0.025em] text-foreground">{title}</h2>
        <p className="mt-2 max-w-md text-base leading-7 text-muted-foreground">{description}</p>
        {action && <div className="mt-6 flex flex-wrap justify-center gap-2">{action}</div>}
        {note && <p className="mt-5 max-w-md text-xs leading-5 text-muted-foreground">{note}</p>}
      </CardContent>
    </Card>
  )
}
