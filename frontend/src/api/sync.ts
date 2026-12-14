import { apiFetch } from './client'

/** Outcomes the sync engine reports in the body (not via HTTP status):
 * a blocked transition is a successful call with a refused change. */
export type SyncOutcome =
  | 'created'
  | 'updated'
  | 'merged'
  | 'noop'
  | 'blocked'
  | 'duplicate'

export interface SyncResult {
  outcome: SyncOutcome | (string & {})
  detail: string
  application_id: number | null
  company: string | null
  role: string | null
  /** The application's status after the event (requested status if unmatched). */
  status: string | null
  sync_event_id: number | null
  prior_outcome: string | null
}

export interface ParsedEmail {
  event_type: string
  company: string | null
  role: string | null
  status: string | null
  deadline: string | null
  /** 0–1; unknown fields stay null — the parser never invents them. */
  confidence: number
  matched_signals: string[]
}

export interface EmailSyncResponse {
  parse: ParsedEmail
  /** Null only on a dry run; a non-recruiting email returns a blocked result. */
  result: SyncResult | null
  dry_run: boolean
}

export interface EmailSyncInput {
  subject: string
  body: string
  sender?: string
}

export interface SyncImportError {
  row?: number
  error?: string
}

export interface SyncImportResponse {
  results: SyncResult[]
  errors: SyncImportError[]
  /** Outcome counts, plus an `errors` count when rows were skipped/warned. */
  summary: Record<string, number>
}

export interface SyncLogEntry {
  id: number
  idempotency_key: string
  source: string
  event_type: string
  company: string | null
  role: string | null
  status: string | null
  outcome: SyncOutcome | (string & {})
  detail: string | null
  application_id: number | null
  created_at: string
}

function emailBody(input: EmailSyncInput): string {
  return JSON.stringify({
    subject: input.subject,
    body: input.body,
    ...(input.sender?.trim() ? { from: input.sender.trim() } : {}),
  })
}

/** Parse a pasted email without applying anything (`?dry_run=true`). */
export function previewEmailSync(input: EmailSyncInput): Promise<EmailSyncResponse> {
  return apiFetch('/sync/email?dry_run=true', { method: 'POST', body: emailBody(input) })
}

/** Apply a pasted email. Pasting the same email twice is a duplicate no-op. */
export function confirmEmailSync(input: EmailSyncInput): Promise<EmailSyncResponse> {
  return apiFetch('/sync/email', { method: 'POST', body: emailBody(input) })
}

/** Import CSV/JSON text. Re-importing the same content changes nothing. */
export function importSync(
  format: 'csv' | 'json',
  content: string,
): Promise<SyncImportResponse> {
  return apiFetch('/sync/import', {
    method: 'POST',
    body: JSON.stringify({ format, content }),
  })
}

/** Recent sync events, newest first (server caps the limit at 200). */
export function getSyncLog(limit = 50): Promise<SyncLogEntry[]> {
  return apiFetch(`/sync/log?limit=${limit}`)
}

/** Gmail connector state (docs/gmail-sync.md). `configured` is the
 * server-level env gate: false means the operator has not set the Google
 * OAuth variables and the connector is inert. Never carries token material. */
export interface GmailStatus {
  configured: boolean
  connected: boolean
  email_address: string | null
  last_synced_at: string | null
  last_sync_counts: GmailSyncCounts | null
  last_sync_error: string | null
}

export interface GmailSyncCounts {
  messages_seen: number
  ignored: number
  created: number
  updated: number
  merged: number
  noop: number
  blocked: number
  duplicate: number
  full_resync: boolean
}

export interface GmailSyncResponse {
  status: GmailStatus
  counts: GmailSyncCounts
}

export function getGmailStatus(): Promise<GmailStatus> {
  return apiFetch('/sync/gmail/status')
}

/** Start the OAuth flow; the caller navigates the browser to the returned
 * Google authorization URL. Rejects with 503 when not configured. */
export function getGmailConnectUrl(): Promise<{ authorization_url: string }> {
  return apiFetch('/sync/gmail/connect')
}

/** Manual "Sync now" — incremental History API sync on the server. */
export function syncGmailNow(): Promise<GmailSyncResponse> {
  return apiFetch('/sync/gmail/sync', { method: 'POST' })
}

/** Revoke the Google grant and delete the stored tokens. */
export function disconnectGmail(): Promise<{ disconnected: boolean }> {
  return apiFetch('/sync/gmail/connection', { method: 'DELETE' })
}
