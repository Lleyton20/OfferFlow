import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  ApiError,
  apiFetch,
  describeApiError,
  isExpiredSessionError,
  isUnauthorized,
  onWakeChange,
  setUnauthorizedHandler,
} from './client'

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

afterEach(() => {
  setUnauthorizedHandler(null)
  vi.unstubAllGlobals()
})

describe('apiFetch unauthorized handling', () => {
  it('notifies the handler on a 401 from a data endpoint', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => jsonResponse(401, { detail: 'Not authenticated' })),
    )

    await expect(apiFetch('/applications')).rejects.toMatchObject({ status: 401 })
    expect(handler).toHaveBeenCalledTimes(1)
  })

  it('does not notify on a 401 from credential endpoints (wrong password)', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => jsonResponse(401, { detail: 'Invalid email or password' })),
    )

    await expect(
      apiFetch('/auth/login', { method: 'POST', body: '{}' }),
    ).rejects.toMatchObject({ status: 401 })
    expect(handler).not.toHaveBeenCalled()
  })

  it('does not notify on the session check itself', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => jsonResponse(401, { detail: 'Invalid or expired session' })),
    )

    await expect(apiFetch('/auth/me')).rejects.toMatchObject({ status: 401 })
    expect(handler).not.toHaveBeenCalled()
  })

  it('does not notify on network failures', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('Failed to fetch')
      }),
    )

    await expect(apiFetch('/applications')).rejects.toMatchObject({ status: 0 })
    expect(handler).not.toHaveBeenCalled()
  })
})

describe('error classification', () => {
  it('recognizes expired-session 401s distinctly from signed-out 401s', () => {
    expect(isExpiredSessionError(new ApiError(401, 'Invalid or expired session'))).toBe(true)
    expect(isExpiredSessionError(new ApiError(401, 'Not authenticated'))).toBe(false)
    expect(isExpiredSessionError(new ApiError(500, 'Invalid or expired session'))).toBe(false)
    expect(isUnauthorized(new ApiError(401, 'Not authenticated'))).toBe(true)
    expect(isUnauthorized(new Error('nope'))).toBe(false)
  })
})

describe('apiFetch cold-start retries', () => {
  it('retries a GET through a network failure and returns the eventual response', async () => {
    const fetchMock = vi
      .fn()
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockResolvedValueOnce(jsonResponse(200, { ok: true }))
    vi.stubGlobal('fetch', fetchMock)

    await expect(apiFetch('/applications')).resolves.toEqual({ ok: true })
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  it('gives up after the wake budget and reports a network error', async () => {
    const fetchMock = vi.fn(async () => {
      throw new TypeError('Failed to fetch')
    })
    vi.stubGlobal('fetch', fetchMock)

    await expect(apiFetch('/applications')).rejects.toMatchObject({ status: 0 })
    expect(fetchMock).toHaveBeenCalledTimes(3)
  }, 15_000)

  it('never retries a POST — a replayed mutation could duplicate it', async () => {
    const fetchMock = vi.fn(async () => {
      throw new TypeError('Failed to fetch')
    })
    vi.stubGlobal('fetch', fetchMock)

    await expect(
      apiFetch('/applications', { method: 'POST', body: '{}' }),
    ).rejects.toMatchObject({ status: 0 })
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('does not retry HTTP error responses', async () => {
    const fetchMock = vi.fn(async () => jsonResponse(500, { detail: 'boom' }))
    vi.stubGlobal('fetch', fetchMock)

    await expect(apiFetch('/applications')).rejects.toMatchObject({ status: 500 })
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('notifies wake listeners while retrying', async () => {
    const states: boolean[] = []
    const unsubscribe = onWakeChange((w) => states.push(w))
    const fetchMock = vi
      .fn()
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockResolvedValueOnce(jsonResponse(200, { ok: true }))
    vi.stubGlobal('fetch', fetchMock)

    await apiFetch('/applications')
    unsubscribe()
    expect(states).toContain(true)
    expect(states[states.length - 1]).toBe(false)
  })
})

describe('error copy', () => {
  it('reserves "Couldn\'t reach the API" for network failures', () => {
    expect(describeApiError(new ApiError(0, 'Could not reach the server.'))).toContain(
      "Couldn't reach the API",
    )
    expect(describeApiError(new ApiError(401, 'Not authenticated'))).toBe(
      'Your session expired. Please log in again.',
    )
    expect(describeApiError(new ApiError(500, 'boom'))).toBe(
      'The API returned an error: boom',
    )
  })
})
