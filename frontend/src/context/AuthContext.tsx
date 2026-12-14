import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import * as authApi from '../api/auth'
import type { RegisterData } from '../api/auth'
import { ApiError, isExpiredSessionError, setUnauthorizedHandler } from '../api/client'
import type { User } from '../types/user'
import { AuthContext } from './useAuth'

export const SESSION_EXPIRED_MESSAGE =
  'Your session expired, so we signed you out. Please log in again.'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  // Set when the session check fails for a reason other than "signed out"
  // (server down, timeout) so routes can show an error + retry instead of
  // treating a dead backend as a signed-out user.
  const [authError, setAuthError] = useState<string | null>(null)
  // Friendly note shown on the login page after a stale session (expired
  // cookie, or one issued before a database reset) signs the user out.
  const [sessionNotice, setSessionNotice] = useState<string | null>(null)
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const location = useLocation()
  const userRef = useRef<User | null>(null)
  const pathRef = useRef(location.pathname)
  useEffect(() => {
    userRef.current = user
  }, [user])
  useEffect(() => {
    pathRef.current = location.pathname
  }, [location.pathname])

  // Cached queries belong to whoever was signed in; never show them to the next account.
  function switchUser(next: User | null) {
    queryClient.clear()
    setUser(next)
  }

  const expireSession = useCallback(() => {
    queryClient.clear()
    setUser(null)
    setAuthError(null)
    setSessionNotice(SESSION_EXPIRED_MESSAGE)
    if (pathRef.current !== '/login') {
      navigate('/login', { replace: true })
    }
  }, [navigate, queryClient])

  // Any data request that comes back 401 mid-session means the session is
  // gone; clear local auth state and land on login with an explanation
  // instead of a signed-in-looking page full of "Not authenticated" banners.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      if (userRef.current) expireSession()
    })
    return () => setUnauthorizedHandler(null)
  }, [expireSession])

  const checkSession = useCallback(() => {
    authApi
      .getMe()
      .then(setUser)
      .catch((err) => {
        if (err instanceof ApiError && err.status === 401) {
          // A stale cookie (or a session that died since sign-in) gets the
          // friendly notice; a plain signed-out visitor does not.
          if (isExpiredSessionError(err) || userRef.current) {
            expireSession()
          } else {
            setUser(null)
          }
        } else {
          console.error(err)
          setAuthError(
            err instanceof ApiError ? err.message : 'Could not reach the server.',
          )
        }
      })
      .finally(() => setIsLoading(false))
  }, [expireSession])

  useEffect(checkSession, [checkSession])

  function retryAuth() {
    setIsLoading(true)
    setAuthError(null)
    checkSession()
  }

  async function login(email: string, password: string) {
    switchUser(await authApi.login({ email, password }))
    setSessionNotice(null)
  }

  async function register(data: RegisterData) {
    switchUser(await authApi.register(data))
    setSessionNotice(null)
  }

  async function startDemo() {
    switchUser(await authApi.startDemo())
    setSessionNotice(null)
  }

  async function logout() {
    await authApi.logout()
    switchUser(null)
  }

  return (
    <AuthContext.Provider
      value={{
        user,
        isLoading,
        authError,
        sessionNotice,
        retryAuth,
        login,
        register,
        logout,
        startDemo,
        setUser,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}
