import { Sparkles } from 'lucide-react'

import { cn } from '@/lib/utils'

type BrandMarkProps = {
  compact?: boolean
  className?: string
}

export function BrandMark({ compact = false, className }: BrandMarkProps) {
  return (
    <div className={cn('flex items-center gap-3', className)}>
      <span className="relative flex size-10 shrink-0 items-center justify-center overflow-hidden rounded-[0.9rem] bg-primary text-primary-foreground shadow-[0_8px_20px_rgba(16,125,116,0.22)]">
        <span className="absolute -right-2 -bottom-2 size-6 rounded-full bg-white/15" />
        <Sparkles className="relative size-5" strokeWidth={2.25} aria-hidden="true" />
      </span>
      {!compact && (
        <span className="min-w-0">
          <span className="block text-[1.2rem] leading-none font-semibold tracking-[-0.035em] text-foreground">
            Aurore
          </span>
          <span className="mt-1.5 block text-xs font-medium tracking-[0.01em] text-muted-foreground">
            Your health, more connected.
          </span>
        </span>
      )}
    </div>
  )
}
