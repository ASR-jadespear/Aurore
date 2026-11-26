import { CircleAlert, LoaderCircle } from 'lucide-react'
import type { ReactNode } from 'react'

import { cn } from '@/lib/utils'

export function Feedback({ children, tone = 'loading', className }: {
  children: ReactNode
  tone?: 'loading' | 'error'
  className?: string
}) {
  const Icon = tone === 'error' ? CircleAlert : LoaderCircle
  return (
    <div role={tone === 'error' ? 'alert' : 'status'} className={cn(
      'flex items-start gap-3 rounded-xl border px-4 py-3 text-sm leading-6',
      tone === 'error' ? 'border-destructive/25 bg-destructive/5 text-destructive' : 'bg-background text-foreground',
      className,
    )}>
      <Icon aria-hidden="true" className={cn('mt-1 size-4 shrink-0', tone === 'loading' && 'animate-spin motion-reduce:animate-none text-primary')} />
      <div className="min-w-0">{children}</div>
    </div>
  )
}
