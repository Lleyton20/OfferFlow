import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  confirmEmailSync,
  disconnectGmail,
  getGmailConnectUrl,
  getGmailStatus,
  getSyncLog,
  importSync,
  previewEmailSync,
  syncGmailNow,
} from './sync'

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('sync api client', () => {
  it('previews an email with dry_run and sends the sender as "from"', async () => {
    const fetchMock = vi.fn(async () =>
      jsonResponse({
        parse: {
          event_type: 'oa_invite',
          company: 'Stripe',
          role: null,
          status: 'Online Assessment',
          deadline: '2027-01-15',
          confidence: 0.85,
          matched_signals: ['complete the assessment'],
        },
        result: null,
        dry_run: true,
      }),
    )
    vi.stubGlobal('fetch', fetchMock)

    const preview = await previewEmailSync({
      subject: 'Next steps',
      body: 'Please complete the assessment by January 15.',
      sender: 'recruiting@stripe.com',
    })

    expect(preview.parse.company).toBe('Stripe')
    expect(preview.result).toBeNull()
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toContain('/sync/email?dry_run=true')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body as string)).toEqual({
      subject: 'Next steps',
      body: 'Please complete the assessment by January 15.',
      from: 'recruiting@stripe.com',
    })
  })

  it('confirms without dry_run and omits a blank sender', async () => {
    const fetchMock = vi.fn(async () =>
      jsonResponse({
        parse: {
          event_type: 'other',
          company: null,
          role: null,
          status: null,
          deadline: null,
          confidence: 0.1,
          matched_signals: [],
        },
        result: {
          outcome: 'blocked',
          detail: 'not recognized as a recruiting status email; nothing applied',
          application_id: null,
          company: null,
          role: null,
          status: null,
          sync_event_id: null,
          prior_outcome: null,
        },
        dry_run: false,
      }),
    )
    vi.stubGlobal('fetch', fetchMock)

    const confirmed = await confirmEmailSync({ subject: 'Hi', body: 'Lunch?', sender: '  ' })
    expect(confirmed.result?.outcome).toBe('blocked')
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toContain('/sync/email')
    expect(url).not.toContain('dry_run')
    expect(JSON.parse(init.body as string)).toEqual({ subject: 'Hi', body: 'Lunch?' })
  })

  it('imports csv/json content and fetches the log with a limit', async () => {
    const fetchMock = vi.fn(async (url: string) =>
      jsonResponse(
        url.includes('/sync/log')
          ? []
          : { results: [], errors: [], summary: { created: 2 } },
      ),
    )
    vi.stubGlobal('fetch', fetchMock)

    const imported = await importSync('csv', 'company,role\nStripe,SWE Intern')
    expect(imported.summary.created).toBe(2)
    await getSyncLog(25)

    const calls = fetchMock.mock.calls as unknown as [string, RequestInit][]
    expect(calls[0][0]).toContain('/sync/import')
    expect(JSON.parse(calls[0][1].body as string)).toEqual({
      format: 'csv',
      content: 'company,role\nStripe,SWE Intern',
    })
    expect(calls[1][0]).toContain('/sync/log?limit=25')
    expect(calls[1][1].credentials).toBe('include')
  })
})

describe('gmail api client', () => {
  it('reads connector status including the not-configured state', async () => {
    const fetchMock = vi.fn(async () =>
      jsonResponse({
        configured: false,
        connected: false,
        email_address: null,
        last_synced_at: null,
        last_sync_counts: null,
        last_sync_error: null,
      }),
    )
    vi.stubGlobal('fetch', fetchMock)

    const status = await getGmailStatus()
    expect(status.configured).toBe(false)
    expect(status.connected).toBe(false)
    const [url] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toContain('/sync/gmail/status')
  })

  it('fetches the Google authorization URL to start connecting', async () => {
    const fetchMock = vi.fn(async () =>
      jsonResponse({ authorization_url: 'https://accounts.google.com/o/oauth2/v2/auth?x=1' }),
    )
    vi.stubGlobal('fetch', fetchMock)

    const { authorization_url } = await getGmailConnectUrl()
    expect(authorization_url).toContain('accounts.google.com')
    const [url] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toContain('/sync/gmail/connect')
  })

  it('syncs now with POST and disconnects with DELETE', async () => {
    const fetchMock = vi.fn(async (url: string) =>
      url.includes('/sync/gmail/sync')
        ? jsonResponse({
            status: {
              configured: true,
              connected: true,
              email_address: 'student@gmail.com',
              last_synced_at: '2026-12-14T00:00:00Z',
              last_sync_counts: null,
              last_sync_error: null,
            },
            counts: {
              messages_seen: 4,
              ignored: 2,
              created: 2,
              updated: 0,
              merged: 0,
              noop: 0,
              blocked: 0,
              duplicate: 0,
              full_resync: true,
            },
          })
        : jsonResponse({ disconnected: true }),
    )
    vi.stubGlobal('fetch', fetchMock)

    const result = await syncGmailNow()
    expect(result.counts.created).toBe(2)
    expect(result.status.email_address).toBe('student@gmail.com')
    expect(await disconnectGmail()).toEqual({ disconnected: true })

    const calls = fetchMock.mock.calls as unknown as Array<[string, RequestInit]>
    expect(calls[0][0]).toContain('/sync/gmail/sync')
    expect(calls[0][1].method).toBe('POST')
    expect(calls[1][0]).toContain('/sync/gmail/connection')
    expect(calls[1][1].method).toBe('DELETE')
  })
})
