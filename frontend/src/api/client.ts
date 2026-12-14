export const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000'

// The free-tier backend can take ~a minute to wake, but a request must never
// hang forever: without a timeout a dead backend leaves the whole app on a
// loading spinner with no error and no way out.
export const API_TIMEOUT_MS = 20_000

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

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), API_TIMEOUT_MS)
  let response: Response
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...init,
      credentials: 'include',
      signal: init.signal ?? controller.signal,
      headers:
        init.body && !(init.body instanceof FormData)
          ? { 'Content-Type': 'application/json', ...init.headers }
          : init.headers,
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError' && !init.signal) {
      throw new ApiError(
        0,
        'The server is taking too long to respond. It may be waking up or down — try again in a moment.',
      )
    }
    throw new ApiError(0, 'Could not reach the server. Check your connection and try again.')
  } finally {
    clearTimeout(timer)
  }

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
