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
    throw new ApiError(response.status, detail)
  }

  if (response.status === 204) {
    return undefined as T
  }
  return response.json() as Promise<T>
}
