import type { ReactNode } from 'react'
import { Navigate } from 'react-router-dom'
import { useAuth } from '../context/useAuth'
import { LoadingSpinner } from './LoadingSpinner'
import { ServerError } from './ServerError'

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const { user, isLoading, authError } = useAuth()

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas">
        <LoadingSpinner />
      </div>
    )
  }

  if (authError && !user) {
    return <ServerError />
  }

  if (!user) {
    return <Navigate to="/login" replace />
  }

  return <>{children}</>
}
