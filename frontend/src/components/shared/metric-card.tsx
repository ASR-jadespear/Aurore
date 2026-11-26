import type { LucideIcon } from 'lucide-react'

import { Card, CardContent } from '@/components/ui/card'

type MetricCardProps = {
  icon: LucideIcon
  label: string
  value: string
  detail: string
}

export function MetricCard({ icon: Icon, label, value, detail }: MetricCardProps) {
  return (
    <Card className="card-shadow border-border/80 py-0 ring-0">
      <CardContent className="flex items-center gap-4 p-5">
        <span className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-secondary text-primary">
          <Icon className="size-5" aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <div className="flex items-baseline gap-2">
            <p className="text-2xl font-semibold tracking-[-0.04em] text-foreground">{value}</p>
            <p className="truncate text-sm font-medium text-foreground">{label}</p>
          </div>
          <p className="mt-0.5 truncate text-xs text-muted-foreground">{detail}</p>
        </div>
      </CardContent>
    </Card>
  )
}
