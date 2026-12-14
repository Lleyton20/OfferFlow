import type { SyncImportResponse } from '../api/sync'

const OUTCOME_LABELS: Record<string, string> = {
  created: 'Created',
  updated: 'Updated',
  merged: 'Merged',
  noop: 'No change',
  blocked: 'Blocked',
  duplicate: 'Duplicate',
}

const OUTCOME_CHIPS: Record<string, string> = {
  created: 'chip chip-brand',
  updated: 'chip chip-brand',
  merged: 'chip chip-brand',
  noop: 'chip chip-neutral',
  duplicate: 'chip chip-neutral',
  blocked: 'chip chip-warning',
}

export function outcomeLabel(outcome: string): string {
  return OUTCOME_LABELS[outcome] ?? outcome
}

export function outcomeChipClass(outcome: string): string {
  return OUTCOME_CHIPS[outcome] ?? 'chip chip-neutral'
}

const EVENT_TYPE_LABELS: Record<string, string> = {
  confirmation: 'Application confirmation',
  oa_invite: 'Online assessment invite',
  interview_invite: 'Interview invite',
  offer: 'Offer',
  rejection: 'Rejection',
  status_update: 'Status update',
  other: 'Not recognized as recruiting',
}

export function eventTypeLabel(eventType: string): string {
  return EVENT_TYPE_LABELS[eventType] ?? eventType.replaceAll('_', ' ')
}

/** "85% · high" — bands match the parser: recognized mail starts ~0.45. */
export function confidenceLabel(confidence: number): string {
  const pct = Math.round(Math.min(Math.max(confidence, 0), 1) * 100)
  const band = confidence >= 0.75 ? 'high' : confidence >= 0.45 ? 'medium' : 'low'
  return `${pct}% · ${band}`
}

export interface SummaryLine {
  outcome: string
  label: string
  count: number
}

const SUMMARY_ORDER = ['created', 'updated', 'merged', 'noop', 'duplicate', 'blocked', 'errors']

/** Import summary counts in a stable, meaningful order (zeros omitted). */
export function importSummaryLines(summary: Record<string, number>): SummaryLine[] {
  const known = SUMMARY_ORDER.filter((key) => (summary[key] ?? 0) > 0)
  const extra = Object.keys(summary).filter(
    (key) => !SUMMARY_ORDER.includes(key) && summary[key] > 0,
  )
  return [...known, ...extra].map((key) => ({
    outcome: key,
    label: key === 'errors' ? 'Row errors/warnings' : outcomeLabel(key),
    count: summary[key],
  }))
}

/** True when an import changed nothing because every row was already known
 * (the re-import no-op) — worth saying plainly instead of looking broken. */
export function isNoOpImport(response: SyncImportResponse): boolean {
  if (response.results.length === 0) return false
  return response.results.every(
    (result) => result.outcome === 'duplicate' || result.outcome === 'noop',
  )
}

/** Guess the import format from a file name, falling back to the content. */
export function detectImportFormat(
  fileName: string | null,
  content: string,
): 'csv' | 'json' {
  if (fileName?.toLowerCase().endsWith('.json')) return 'json'
  if (fileName?.toLowerCase().endsWith('.csv')) return 'csv'
  const trimmed = content.trimStart()
  return trimmed.startsWith('{') || trimmed.startsWith('[') ? 'json' : 'csv'
}
