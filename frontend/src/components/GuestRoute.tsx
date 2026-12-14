import type { ReactNode } from 'react'
import { Navigate } from 'react-router-dom'
import { useAuth } from '../context/useAuth'
import { AppShellSkeleton } from './AppShellSkeleton'
import { ServerError } from './ServerError'

/** Renders children only for signed-out visitors; sends signed-in users to the dashboard. */
export function GuestRoute({ children }: { children: ReactNode }) {
  const { user, isLoading, authError } = useAuth()

  if (isLoading) {
    return <AppShellSkeleton />
  }

  if (authError && !user) {
    return <ServerError />
  }

  if (user) {
    return <Navigate to="/dashboard" replace />
  }

  return <>{children}</>
}
