import { MapPinOff } from 'lucide-react'
import { Link } from 'react-router-dom'

import { EmptyState } from '@/components/shared/empty-state'
import { Button } from '@/components/ui/button'

export function NotFoundPage() {
  return (
    <EmptyState
      icon={MapPinOff}
      title="This page isn’t part of the care journey"
      description="The address may have changed, or the page may not exist in this prototype."
      action={
        <Button asChild className="h-10 rounded-xl px-4">
          <Link to="/">Back to overview</Link>
        </Button>
      }
    />
  )
}
