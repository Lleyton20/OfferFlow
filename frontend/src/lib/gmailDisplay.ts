import type { GmailStatus, GmailSyncCounts } from '../api/sync'

/** One-line state for the Gmail card header chip. */
export function gmailStateLabel(status: GmailStatus): string {
  if (!status.configured) return 'Not configured'
  if (!status.connected) return 'Not connected'
  return 'Connected'
}

export function gmailStateChipClass(status: GmailStatus): string {
  if (!status.configured) return 'chip chip-neutral'
  if (!status.connected) return 'chip chip-neutral'
  return 'chip chip-brand'
}

/** "12 checked · 2 created · 1 updated · 9 ignored" — zeros omitted except
 * the checked count, so an all-ignored sync still reads as having run. */
export function gmailCountsLine(counts: GmailSyncCounts): string {
  const parts = [`${counts.messages_seen} checked`]
  const labeled: Array<[keyof GmailSyncCounts, string]> = [
    ['created', 'created'],
    ['updated', 'updated'],
    ['merged', 'merged'],
    ['duplicate', 'already synced'],
    ['blocked', 'blocked'],
    ['ignored', 'ignored'],
  ]
  for (const [key, label] of labeled) {
    const value = counts[key]
    if (typeof value === 'number' && value > 0) parts.push(`${value} ${label}`)
  }
  return parts.join(' · ')
}

/** Toast copy for the ?gmail= result code the OAuth callback redirects
 * back with. Null for anything unrecognized (no toast). */
export function gmailRedirectMessage(
  param: string | null,
): { text: string; isError: boolean } | null {
  switch (param) {
    case 'connected':
      return { text: 'Gmail connected — run Sync now to scan recent recruiting mail.', isError: false }
    case 'cancelled':
      return { text: 'Gmail connection cancelled. Nothing was connected.', isError: false }
    case 'error':
      return {
        text: 'Gmail connection failed. Please try connecting again.',
        isError: true,
      }
    default:
      return null
  }
}
