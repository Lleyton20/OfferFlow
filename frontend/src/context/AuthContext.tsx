import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { getApplications } from '../api/applications'
import * as authApi from '../api/auth'
import type { RegisterData } from '../api/auth'
import { ApiError, isExpiredSessionError, setUnauthorizedHandler } from '../api/client'
import { getContacts } from '../api/contacts'
import { getResumes } from '../api/resumes'
import { prefetchCoreRoutes } from '../lib/prefetch'
import { clearUserSnapshot, loadUserSnapshot, saveUserSnapshot } from '../lib/sessionCache'
import { clearSessionToken, saveSessionToken } from '../lib/sessionToken'
import type { User } from '../types/user'
import { AuthContext } from './useAuth'

export const SESSION_EXPIRED_MESSAGE =
  'Your session expired, so we signed you out. Please log in again.'

export function AuthProvider({ children }: { children: ReactNode }) {
  // Seed from the last-known user snapshot so a reload renders the
  // signed-in shell immediately instead of gating the whole app on
  // /auth/me — which, against a cold free-tier server, was a 30-60s
  // spinner. The session check below still runs and remains the
  // authority: a 401 signs out and clears the snapshot.
  const [user, setUserState] = useState<User | null>(() => loadUserSnapshot())
  const [isLoading, setIsLoading] = useState(() => loadUserSnapshot() === null)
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

  // Every user change keeps the snapshot in sync, so the next reload
  // starts from the freshest known state (or from signed-out). Signing
  // out also drops the stored Bearer fallback token.
  const setUser = useCallback((next: User | null) => {
    setUserState(next)
    if (next) {
      saveUserSnapshot(next)
    } else {
      clearUserSnapshot()
      clearSessionToken()
    }
  }, [])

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
  }, [navigate, queryClient, setUser])

  // Any data request that comes back 401 mid-session means the session is
  // gone; clear local auth state and land on login with an explanation
  // instead of a signed-in-looking page full of "Not authenticated" banners.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      if (userRef.current) expireSession()
    })
    return () => setUnauthorizedHandler(null)
  }, [expireSession])

  // Once signed in, warm the routes and data the user is most likely to
  // open next, in the background — the dashboard then renders from cache
  // instead of paying a cold fetch on click.
  const warmUp = useCallback(() => {
    prefetchCoreRoutes()
    void queryClient.prefetchQuery({ queryKey: ['applications'], queryFn: getApplications })
    void queryClient.prefetchQuery({ queryKey: ['resumes'], queryFn: getResumes })
    void queryClient.prefetchQuery({ queryKey: ['contacts'], queryFn: getContacts })
  }, [queryClient])

  const checkSession = useCallback(() => {
    authApi
      .getMe()
      .then((verified) => {
        setUser(verified)
        warmUp()
      })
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
  }, [expireSession, setUser, warmUp])

  useEffect(checkSession, [checkSession])

  function retryAuth() {
    setIsLoading(true)
    setAuthError(null)
    checkSession()
  }

  async function login(email: string, password: string) {
    const { session_token, ...user } = await authApi.login({ email, password })
    saveSessionToken(session_token)
    switchUser(user)
    setSessionNotice(null)
    warmUp()
  }

  async function register(data: RegisterData) {
    const { session_token, ...user } = await authApi.register(data)
    saveSessionToken(session_token)
    switchUser(user)
    setSessionNotice(null)
    warmUp()
  }

  async function startDemo() {
    const { session_token, ...user } = await authApi.startDemo()
    saveSessionToken(session_token)
    switchUser(user)
    setSessionNotice(null)
    warmUp()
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
