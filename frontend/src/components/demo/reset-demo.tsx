import { RotateCcw } from 'lucide-react'
import { AlertDialog } from 'radix-ui'
import { useState } from 'react'

import { Feedback } from '@/components/shared/feedback'
import { Button } from '@/components/ui/button'
import { dataMode } from '@/features/demo/api-client'
import { useDemoSession } from '@/features/demo/session-context'

export function ResetDemo() {
  const { resetDemo } = useDemoSession()
  const [open, setOpen] = useState(false)
  const [pending, setPending] = useState(false)
  const [failed, setFailed] = useState(false)
  const [notice, setNotice] = useState('')

  async function confirm() {
    setPending(true)
    setFailed(false)
    try {
      await resetDemo()
      setOpen(false)
      setNotice('Demo reset. The sample history is ready for a new walkthrough.')
    } catch {
      setFailed(true)
    } finally {
      setPending(false)
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
      <AlertDialog.Root open={open} onOpenChange={(next) => {
        if (pending) return
        setOpen(next)
        setFailed(false)
        if (next) setNotice('')
      }}>
        <AlertDialog.Trigger asChild>
          <Button variant="outline" className="h-11 bg-card px-4"><RotateCcw aria-hidden="true" /> Reset demo data</Button>
        </AlertDialog.Trigger>
        <AlertDialog.Portal>
          <AlertDialog.Overlay className="fixed inset-0 z-50 bg-foreground/35 data-open:animate-in data-open:fade-in-0 motion-reduce:animate-none" />
          <AlertDialog.Content
            className="card-shadow fixed top-1/2 left-1/2 z-50 w-[calc(100%-2rem)] max-w-md -translate-1/2 rounded-2xl border bg-card p-5 sm:p-6"
            onEscapeKeyDown={(event) => { if (pending) event.preventDefault() }}
          >
            <AlertDialog.Title className="text-xl font-semibold tracking-tight">Reset synthetic demo data?</AlertDialog.Title>
            <AlertDialog.Description className="mt-2 text-base leading-7 text-muted-foreground">
              {dataMode === 'mock'
                ? 'This clears assessments created in this browser and your selected slot.'
                : 'This removes assessments created for the local demo patient, including unfinished runs, and clears your selected slot.'}
              {' '}The sample history stays available.
            </AlertDialog.Description>
            {failed && <Feedback tone="error" className="mt-4">Reset couldn’t be confirmed. {dataMode === 'mock' ? 'Check browser storage access' : 'Check that the local demo API is running'} and try again.</Feedback>}
            {pending && <Feedback className="mt-4">Resetting demo data…</Feedback>}
            <div className="mt-5 flex flex-wrap justify-end gap-2">
              <AlertDialog.Cancel asChild>
                <Button variant="outline" className="h-11 px-4" disabled={pending}>Cancel</Button>
              </AlertDialog.Cancel>
              <Button className="h-11 px-4" variant="destructive" disabled={pending} onClick={() => void confirm()}>
                {pending ? 'Resetting…' : 'Reset demo'}
              </Button>
            </div>
          </AlertDialog.Content>
        </AlertDialog.Portal>
      </AlertDialog.Root>
      <span role="status" className="text-sm text-secondary-foreground">{notice}</span>
    </div>
  )
}
