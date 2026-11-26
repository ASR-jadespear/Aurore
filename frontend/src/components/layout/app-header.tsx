import { FlaskConical, Menu } from 'lucide-react'
import { useLocation } from 'react-router-dom'

import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { SheetTrigger } from '@/components/ui/sheet'

import { routeTitles } from './navigation-data'

export function AppHeader() {
  const { pathname } = useLocation()
  const title = routeTitles[pathname] ?? 'Aurore'

  return (
    <header className="sticky top-0 z-30 flex h-[4.5rem] items-center border-b bg-card/95 px-4 backdrop-blur-sm sm:px-6 lg:px-8">
      <SheetTrigger asChild>
        <Button variant="ghost" size="icon-lg" className="mr-2 size-11 lg:hidden" aria-label="Open navigation">
          <Menu className="size-5" />
        </Button>
      </SheetTrigger>

      <div className="min-w-0">
        <p className="text-xs font-semibold tracking-[0.09em] text-muted-foreground uppercase">
          Aurore <span className="hidden sm:inline">patient portal</span>
        </p>
        <p className="truncate text-base font-semibold tracking-[-0.02em] text-foreground">{title}</p>
      </div>

      <div className="ml-auto flex shrink-0 items-center gap-2 pl-2 sm:gap-4">
        <Badge variant="outline" className="h-7 gap-1.5 border-primary/25 bg-secondary px-2.5 font-semibold tracking-wide text-secondary-foreground">
          <FlaskConical aria-hidden="true" /> DEMO MODE
        </Badge>
        <div className="hidden h-8 w-px bg-border md:block" />
        <div className="hidden items-center gap-2.5 md:flex">
          <Avatar size="lg">
            <AvatarFallback className="bg-primary text-sm font-semibold text-primary-foreground">AT</AvatarFallback>
          </Avatar>
          <div className="hidden leading-tight md:block">
            <p className="text-sm font-semibold text-foreground">Alex Taylor</p>
            <p className="text-xs text-muted-foreground">Synthetic patient</p>
          </div>
        </div>
      </div>
    </header>
  )
}
