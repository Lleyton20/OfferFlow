import type { ReactNode } from 'react'
import { Navigate } from 'react-router-dom'
import { useAuth } from '../context/useAuth'
import { AppShellSkeleton } from './AppShellSkeleton'
import { ServerError } from './ServerError'

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const { user, isLoading, authError } = useAuth()

  if (isLoading) {
    return <AppShellSkeleton label="Loading your workspace" />
  }

  if (authError && !user) {
    return <ServerError />
  }

  if (!user) {
    return <Navigate to="/login" replace />
  }

  return <>{children}</>
}
