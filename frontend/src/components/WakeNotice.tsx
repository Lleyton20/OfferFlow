import { useEffect, useState } from 'react'
import { onWakeChange } from '../api/client'
import { LoadingSpinner } from './LoadingSpinner'

/**
 * Small floating notice shown while the API client is riding out a
 * free-tier cold start (see WAKE_ATTEMPT_TIMEOUTS_MS in api/client).
 * Without it, the honest 30-60s wake looked exactly like a hung page.
 */
export function WakeNotice() {
  const [waking, setWaking] = useState(false)

  useEffect(() => onWakeChange(setWaking), [])

  if (!waking) return null
  return (
    <div
      className="fixed bottom-4 left-1/2 z-50 -translate-x-1/2 rounded-full border border-line bg-surface px-4 py-2 shadow-lg"
      role="status"
    >
      <LoadingSpinner label="Waking the server — free tier, this can take up to a minute…" />
    </div>
  )
}
