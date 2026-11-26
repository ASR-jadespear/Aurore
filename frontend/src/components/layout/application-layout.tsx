import { useEffect, useRef, useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'

import { Sheet, SheetContent, SheetDescription, SheetTitle } from '@/components/ui/sheet'

import { AppHeader } from './app-header'
import { AppSidebar } from './app-sidebar'

export function ApplicationLayout() {
  const [mobileNavigationOpen, setMobileNavigationOpen] = useState(false)
  const { pathname } = useLocation()
  const main = useRef<HTMLElement>(null)
  const previousPath = useRef(pathname)
  const drawerNavigated = useRef(false)

  useEffect(() => {
    if (previousPath.current === pathname) return
    previousPath.current = pathname
    window.scrollTo(0, 0)
    if (!main.current?.contains(document.activeElement)) main.current?.focus({ preventScroll: true })
  }, [pathname])

  return (
    <Sheet open={mobileNavigationOpen} onOpenChange={setMobileNavigationOpen}>
      <div className="min-h-screen bg-background">
        <a href="#main-content" className="sr-only z-50 rounded-lg bg-card p-3 font-semibold focus:not-sr-only focus:fixed focus:top-2 focus:left-2">
          Skip to content
        </a>
        <aside className="fixed inset-y-0 left-0 z-40 hidden w-72 border-r border-sidebar-border lg:block">
          <AppSidebar />
        </aside>

        <div className="min-h-screen lg:pl-72">
          <AppHeader />
          <main ref={main} id="main-content" tabIndex={-1} className="scroll-mt-[4.5rem] px-4 py-6 outline-none sm:px-6 sm:py-8 lg:px-8 lg:py-9">
            <div className="mx-auto w-full max-w-[80rem]">
              <Outlet />
            </div>
          </main>
        </div>

        <SheetContent side="left" className="w-[19rem] max-w-[88vw] gap-0 p-0"
          onCloseAutoFocus={(event) => {
            if (!drawerNavigated.current) return
            drawerNavigated.current = false
            event.preventDefault()
            if (!main.current?.contains(document.activeElement)) main.current?.focus({ preventScroll: true })
          }}>
          <SheetTitle className="sr-only">Aurore navigation</SheetTitle>
          <SheetDescription className="sr-only">Navigate between Aurore prototype sections.</SheetDescription>
          <AppSidebar onNavigate={() => {
            drawerNavigated.current = true
            setMobileNavigationOpen(false)
          }} />
        </SheetContent>
      </div>
    </Sheet>
  )
}
