import { describe, expect, it } from 'vitest'
import type { SyncImportResponse, SyncResult } from '../api/sync'
import {
  confidenceLabel,
  detectImportFormat,
  eventTypeLabel,
  importSummaryLines,
  isNoOpImport,
  outcomeChipClass,
  outcomeLabel,
} from './syncDisplay'

function result(outcome: string): SyncResult {
  return {
    outcome,
    detail: '',
    application_id: null,
    company: 'Stripe',
    role: 'SWE Intern',
    status: null,
    sync_event_id: null,
    prior_outcome: null,
  }
}

function importResponse(outcomes: string[]): SyncImportResponse {
  return { results: outcomes.map(result), errors: [], summary: {} }
}

describe('sync display helpers', () => {
  it('labels outcomes and falls back to the raw value', () => {
    expect(outcomeLabel('created')).toBe('Created')
    expect(outcomeLabel('noop')).toBe('No change')
    expect(outcomeLabel('something_new')).toBe('something_new')
    expect(outcomeChipClass('blocked')).toContain('chip-warning')
    expect(outcomeChipClass('duplicate')).toContain('chip-neutral')
    expect(outcomeChipClass('unknown')).toContain('chip-neutral')
  })

  it('labels event types', () => {
    expect(eventTypeLabel('oa_invite')).toBe('Online assessment invite')
    expect(eventTypeLabel('other')).toBe('Not recognized as recruiting')
    expect(eventTypeLabel('custom_event')).toBe('custom event')
  })

  it('bands confidence like the parser scores it', () => {
    expect(confidenceLabel(0.97)).toBe('97% · high')
    expect(confidenceLabel(0.57)).toBe('57% · medium')
    expect(confidenceLabel(0.1)).toBe('10% · low')
  })

  it('orders import summary lines and omits zeros', () => {
    const lines = importSummaryLines({ blocked: 1, created: 3, noop: 0, errors: 2, updated: 1 })
    expect(lines).toEqual([
      { outcome: 'created', label: 'Created', count: 3 },
      { outcome: 'updated', label: 'Updated', count: 1 },
      { outcome: 'blocked', label: 'Blocked', count: 1 },
      { outcome: 'errors', label: 'Row errors/warnings', count: 2 },
    ])
  })

  it('detects the re-import no-op only when nothing changed', () => {
    expect(isNoOpImport(importResponse(['duplicate', 'noop']))).toBe(true)
    expect(isNoOpImport(importResponse(['duplicate', 'created']))).toBe(false)
    expect(isNoOpImport(importResponse([]))).toBe(false)
  })

  it('detects import format from file name, then content', () => {
    expect(detectImportFormat('apps.JSON', 'company,role')).toBe('json')
    expect(detectImportFormat('apps.csv', '[{"company":"Stripe"}]')).toBe('csv')
    expect(detectImportFormat(null, '  [{"company":"Stripe"}]')).toBe('json')
    expect(detectImportFormat(null, 'company,role\nStripe,SWE Intern')).toBe('csv')
  })
})
