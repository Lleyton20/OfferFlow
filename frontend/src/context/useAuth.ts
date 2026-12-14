import { createContext, useContext } from 'react'
import type { RegisterData } from '../api/auth'
import type { User } from '../types/user'

export interface AuthContextValue {
  user: User | null
  isLoading: boolean
  authError: string | null
  sessionNotice: string | null
  retryAuth: () => void
  login: (email: string, password: string) => Promise<void>
  register: (data: RegisterData) => Promise<void>
  logout: () => Promise<void>
  startDemo: () => Promise<void>
  setUser: (user: User) => void
}

export const AuthContext = createContext<AuthContextValue | null>(null)

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return context
}
