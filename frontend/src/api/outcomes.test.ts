import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  createOutcome,
  deleteOutcome,
  flagOutcome,
  getMyOutcomes,
  getOutcomes,
  updateOutcome,
  type OutcomeWinInput,
} from './outcomes'

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

const INPUT: OutcomeWinInput = {
  display_name: null,
  is_anonymous: true,
  school: 'Grambling State University',
  company: 'Stripe',
  role: 'Software Engineer Intern',
  season: 'Summer 2027',
  outcome_type: 'internship',
  note: null,
}

describe('outcomes api client', () => {
  it('fetches the public wall with a limit', async () => {
    const fetchMock = vi.fn(async () => jsonResponse({ items: [], count: 0 }))
    vi.stubGlobal('fetch', fetchMock)

    const wall = await getOutcomes(3)
    expect(wall.count).toBe(0)
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/outcomes?limit=3'),
      expect.objectContaining({ credentials: 'include' }),
    )
  })

  it('creates, edits, deletes, flags, and lists mine', async () => {
    const fetchMock = vi.fn(async () => jsonResponse({ id: 9, status: 'flagged' }))
    vi.stubGlobal('fetch', fetchMock)

    await createOutcome(INPUT)
    await updateOutcome(9, INPUT)
    await deleteOutcome(9)
    await flagOutcome(9, 'Looks fake')
    await getMyOutcomes()

    const calls = fetchMock.mock.calls as unknown as [string, RequestInit][]
    expect(calls[0][0]).toContain('/outcomes')
    expect(calls[0][1].method).toBe('POST')
    expect(JSON.parse(calls[0][1].body as string)).toEqual(INPUT)
    expect(calls[1][0]).toContain('/outcomes/9')
    expect(calls[1][1].method).toBe('PATCH')
    expect(calls[2][1].method).toBe('DELETE')
    expect(calls[3][0]).toContain('/outcomes/9/flag')
    expect(JSON.parse(calls[3][1].body as string)).toEqual({ reason: 'Looks fake' })
    expect(calls[4][0]).toContain('/outcomes/mine')
  })
})
