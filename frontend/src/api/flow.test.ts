import { afterEach, describe, expect, it, vi } from 'vitest'
import { approveFlowJob, getFlowQueue, saveFlowDraft, skipFlowJob } from './flow'

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('flow api client', () => {
  it('fetches the queue with a limit', async () => {
    const fetchMock = vi.fn(async () =>
      jsonResponse({ fresh_window_days: 14, generated_at: '', skip_reasons: [], items: [] }),
    )
    vi.stubGlobal('fetch', fetchMock)

    const queue = await getFlowQueue(5)
    expect(queue.fresh_window_days).toBe(14)
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/flow/queue?limit=5'),
      expect.objectContaining({ credentials: 'include' }),
    )
  })

  it('approves, skips with a reason, and saves drafts', async () => {
    const fetchMock = vi.fn(async (url: string) =>
      jsonResponse(
        url.includes('/approve')
          ? { application_id: 7, apply_url: 'https://example.com/apply', already_approved: false }
          : { ok: true },
      ),
    )
    vi.stubGlobal('fetch', fetchMock)

    const approved = await approveFlowJob(3)
    expect(approved.apply_url).toBe('https://example.com/apply')
    await skipFlowJob(4, 'not_my_track')
    await saveFlowDraft(5, 'My words')

    const calls = fetchMock.mock.calls as unknown as [string, RequestInit][]
    expect(calls[0][0]).toContain('/flow/3/approve')
    expect(calls[0][1].method).toBe('POST')
    expect(calls[1][0]).toContain('/flow/4/skip')
    expect(JSON.parse(calls[1][1].body as string)).toEqual({ reason: 'not_my_track' })
    expect(calls[2][0]).toContain('/flow/5/draft')
    expect(calls[2][1].method).toBe('PATCH')
    expect(JSON.parse(calls[2][1].body as string)).toEqual({ draft_text: 'My words' })
  })
})
