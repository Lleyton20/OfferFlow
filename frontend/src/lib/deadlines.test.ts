import { describe, expect, it } from 'vitest'
import type { Application } from '../types/application'
import { dueSoon } from './deadlines'

function app(partial: Partial<Application>): Application {
  return {
    id: 1,
    company: 'Acme',
    role: 'SWE Intern',
    date_applied: '2026-12-01',
    status: 'Online Assessment',
    referral_used: false,
    contact_person: null,
    job_description: null,
    match_score: null,
    strengths: [],
    weaknesses: [],
    notes: null,
    resume_id: null,
    job_url: null,
    location: null,
    deadline: null,
    source: 'manual',
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
    status_history: [],
    ...partial,
  }
}

const today = new Date(2026, 11, 14)

describe('dueSoon', () => {
  it('sorts overdue and upcoming deadlines soonest first', () => {
    const items = dueSoon(
      [
        app({ id: 1, deadline: '2026-12-20' }),
        app({ id: 2, deadline: '2026-12-13' }),
        app({ id: 3, deadline: '2026-12-14' }),
      ],
      today,
    )
    expect(items.map((i) => i.application.id)).toEqual([2, 3, 1])
    expect(items.map((i) => i.label)).toEqual(['1d overdue', 'Due today', 'Due in 6d'])
  })

  it('skips terminal, missing, and far-off deadlines', () => {
    const items = dueSoon(
      [
        app({ id: 1, deadline: '2026-12-15', status: 'Rejected' }),
        app({ id: 2, deadline: null }),
        app({ id: 3, deadline: '2027-02-01' }),
      ],
      today,
    )
    expect(items).toEqual([])
  })
})
