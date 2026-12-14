import { describe, expect, it } from 'vitest'
import type { GmailStatus, GmailSyncCounts } from '../api/sync'
import { gmailCountsLine, gmailRedirectMessage, gmailStateLabel } from './gmailDisplay'

const baseStatus: GmailStatus = {
  configured: true,
  connected: false,
  email_address: null,
  last_synced_at: null,
  last_sync_counts: null,
  last_sync_error: null,
}

const baseCounts: GmailSyncCounts = {
  messages_seen: 0,
  ignored: 0,
  created: 0,
  updated: 0,
  merged: 0,
  noop: 0,
  blocked: 0,
  duplicate: 0,
  full_resync: false,
}

describe('gmailStateLabel', () => {
  it('distinguishes not-configured, not-connected, and connected', () => {
    expect(gmailStateLabel({ ...baseStatus, configured: false })).toBe('Not configured')
    expect(gmailStateLabel(baseStatus)).toBe('Not connected')
    expect(gmailStateLabel({ ...baseStatus, connected: true })).toBe('Connected')
  })
})

describe('gmailCountsLine', () => {
  it('summarizes outcomes and omits zeros', () => {
    expect(
      gmailCountsLine({ ...baseCounts, messages_seen: 12, created: 2, updated: 1, ignored: 9 }),
    ).toBe('12 checked · 2 created · 1 updated · 9 ignored')
  })

  it('still reports a sync that found nothing new', () => {
    expect(gmailCountsLine(baseCounts)).toBe('0 checked')
    expect(gmailCountsLine({ ...baseCounts, messages_seen: 3, duplicate: 3 })).toBe(
      '3 checked · 3 already synced',
    )
  })
})

describe('gmailRedirectMessage', () => {
  it('maps callback result codes to toast copy', () => {
    expect(gmailRedirectMessage('connected')?.isError).toBe(false)
    expect(gmailRedirectMessage('cancelled')?.text).toContain('cancelled')
    expect(gmailRedirectMessage('error')?.isError).toBe(true)
  })

  it('ignores unknown or missing params', () => {
    expect(gmailRedirectMessage(null)).toBeNull()
    expect(gmailRedirectMessage('something-else')).toBeNull()
  })
})
