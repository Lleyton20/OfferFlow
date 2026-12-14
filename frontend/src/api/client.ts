import { loadSessionToken } from '../lib/sessionToken'

export const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000'

// The free-tier backend can take ~a minute to wake, but a request must never
// hang forever: without a timeout a dead backend leaves the whole app on a
// loading spinner with no error and no way out.
export const API_TIMEOUT_MS = 20_000

// Cold-start budget for idempotent requests. When the free-tier server has
// spun down, the first request either hangs (platform waking it) or fails
// outright; either way it can take 30-60s before the server answers at all.
// A single 20s timeout therefore guaranteed a failed first page load after
// any idle period. GETs are safe to retry, so they get a growing timeout
// budget: most wake-ups land inside the second or third attempt, while a
// warm server answers the first attempt in well under a second and never
// notices the extra headroom.
export const WAKE_ATTEMPT_TIMEOUTS_MS = [API_TIMEOUT_MS, 35_000, 50_000]
const WAKE_RETRY_DELAYS_MS = [600, 1_200]

type WakeListener = (waking: boolean) => void
const wakeListeners = new Set<WakeListener>()

/** Notified while a request is in wake-up retries, so the UI can say
 * "waking the server" instead of leaving a bare spinner up. */
export function onWakeChange(listener: WakeListener): () => void {
  wakeListeners.add(listener)
  return () => {
    wakeListeners.delete(listener)
  }
}

function emitWake(waking: boolean): void {
  for (const listener of wakeListeners) {
    try {
      listener(waking)
    } catch {
      // A broken listener must never break a request.
    }
  }
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

/** True when the API rejected the request because the session is gone
 * (expired, or issued by a database that no longer exists). */
export function isUnauthorized(err: unknown): err is ApiError {
  return err instanceof ApiError && err.status === 401
}

/** True when a 401 came from a cookie the server no longer accepts, as
 * opposed to simply not being signed in. The backend distinguishes the
 * two: no cookie is "Not authenticated", a stale cookie is
 * "Invalid or expired session". */
export function isExpiredSessionError(err: unknown): boolean {
  return isUnauthorized(err) && /invalid or expired/i.test(err.message)
}

/** Banner copy that keeps auth failures distinct from network failures:
 * "Couldn't reach the API" is only honest when the request never landed. */
export function describeApiError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 0) return `Couldn't reach the API: ${err.message}`
    if (err.status === 401) return 'Your session expired. Please log in again.'
    return `The API returned an error: ${err.message}`
  }
  return "Couldn't reach the API. Check your connection and try again."
}

// A 401 from a data endpoint mid-session means the session died under the
// user (expired cookie, wiped database). The AuthProvider registers a
// handler so the app can clear auth state and send them to login instead
// of leaving a signed-in-looking page full of error banners. Credential
// endpoints are exempt: a 401 there is a form error ("wrong password"),
// and /auth/me is the session check itself, handled by the provider.
const UNAUTHORIZED_EXEMPT_PATHS = [
  '/auth/login',
  '/auth/register',
  '/auth/demo',
  '/auth/forgot-password',
  '/auth/reset-password',
  '/auth/me',
]

let unauthorizedHandler: (() => void) | null = null

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler
}

async function fetchOnce(path: string, init: RequestInit, timeoutMs: number): Promise<Response> {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)
  // Bearer fallback for browsers that block the cross-site cookie (see
  // lib/sessionToken): when a session token is stored and the caller did
  // not set their own Authorization header, send the token. The backend
  // accepts it interchangeably with the cookie.
  const storedToken = loadSessionToken()
  const callerHeaders = new Headers(init.headers)
  if (storedToken && !callerHeaders.has('Authorization')) {
    callerHeaders.set('Authorization', `Bearer ${storedToken}`)
  }
  if (init.body && !(init.body instanceof FormData) && !callerHeaders.has('Content-Type')) {
    callerHeaders.set('Content-Type', 'application/json')
  }
  try {
    return await fetch(`${API_URL}${path}`, {
      ...init,
      credentials: 'include',
      signal: init.signal ?? controller.signal,
      headers: callerHeaders,
    })
  } finally {
    clearTimeout(timer)
  }
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  // Only idempotent requests with no caller-managed signal are retried:
  // replaying a POST could duplicate a mutation, and a caller's own abort
  // (e.g. a component unmounting) must stay final.
  const method = (init.method ?? 'GET').toUpperCase()
  const retryable = (method === 'GET' || method === 'HEAD') && !init.signal
  const timeouts = retryable ? WAKE_ATTEMPT_TIMEOUTS_MS : [API_TIMEOUT_MS]

  let response: Response | undefined
  let timedOut = false
  for (let attempt = 0; attempt < timeouts.length; attempt++) {
    if (attempt > 0) {
      emitWake(true)
      await sleep(WAKE_RETRY_DELAYS_MS[attempt - 1] ?? 1_200)
    }
    try {
      response = await fetchOnce(path, init, timeouts[attempt])
      break
    } catch (err) {
      timedOut = err instanceof DOMException && err.name === 'AbortError'
      // Any other rejection is a network-level failure (server asleep,
      // DNS, connection reset while the platform wakes) — also retryable.
    }
  }
  if (response === undefined) {
    emitWake(false)
    if (timedOut) {
      throw new ApiError(
        0,
        'The server is taking too long to respond. It may be waking up or down — try again in a moment.',
      )
    }
    throw new ApiError(0, 'Could not reach the server. Check your connection and try again.')
  }
  if (timeouts.length > 1) emitWake(false)

  if (!response.ok) {
    let detail = `Request failed with status ${response.status}`
    try {
      const body = await response.json()
      detail = body.detail ?? detail
    } catch {
      // response had no JSON body
    }
    const error = new ApiError(response.status, detail)
    if (response.status === 401 && !UNAUTHORIZED_EXEMPT_PATHS.includes(path)) {
      unauthorizedHandler?.()
    }
    throw error
  }

  if (response.status === 204) {
    return undefined as T
  }
  return response.json() as Promise<T>
}
