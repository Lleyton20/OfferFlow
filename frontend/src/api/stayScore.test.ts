import { describe, expect, it } from 'vitest'
import { approvalsBreakdownLine, approvalsLine, parseStayScore } from './stayScore'

const base = {
  company: 'Example Corp',
  matched_company: 'Example Corp',
  status: 'h1b_history',
  label: 'Sponsors H-1B (history)',
  evidence: 'Example Corp: 1,234 H-1B approvals in FY2024 · USCIS H-1B Employer Data Hub',
  postings: { active: 0, excluded: 0, friendly: 0, unstated: 0 },
  methodology: 'log-scaled',
  cpt_opt_note: '',
  how_it_works: '',
  disclaimer: 'History is not a guarantee.',
}

describe('parseStayScore', () => {
  it('parses real USCIS counts with year, denials, split and data kind', () => {
    const result = parseStayScore(
      {
        ...base,
        stay_score: 86,
        approvals: 1234,
        approvals_year: 2024,
        denials: 16,
        initial_approvals: 1000,
        continuing_approvals: 234,
        initial_denials: 11,
        continuing_denials: 5,
        data_kind: 'uscis',
        source: 'USCIS H-1B Employer Data Hub',
      },
      'Example Corp',
    )
    expect(result.approvals).toBe(1234)
    expect(result.approvalsYear).toBe(2024)
    expect(result.denials).toBe(16)
    expect(result.initialApprovals).toBe(1000)
    expect(result.continuingApprovals).toBe(234)
    expect(result.dataKind).toBe('uscis')
    expect(approvalsLine(result)).toBe(
      '1,234 approvals in FY2024 · USCIS H-1B Employer Data Hub',
    )
    expect(approvalsBreakdownLine(result)).toBe(
      '1,000 initial + 234 continuing approvals · 16 denials',
    )
  })

  it('labels seed-only results as curated with no invented count', () => {
    const result = parseStayScore(
      {
        ...base,
        stay_score: 70,
        approvals: null,
        approvals_year: null,
        denials: null,
        data_kind: 'curated_seed',
        source: 'curated seed — verify on posting',
      },
      'Example Corp',
    )
    expect(result.approvals).toBeNull()
    expect(result.dataKind).toBe('curated_seed')
    expect(approvalsLine(result)).toContain('Curated seed')
    expect(approvalsBreakdownLine(result)).toBeNull()
  })

  it('unknown company: null score, no counts line', () => {
    const result = parseStayScore(
      {
        ...base,
        matched_company: null,
        status: 'unknown',
        evidence: null,
        stay_score: null,
        approvals: null,
        approvals_year: null,
        data_kind: null,
        source: null,
      },
      'Nope Inc',
    )
    expect(result.stayScore).toBeNull()
    expect(approvalsLine(result)).toBeNull()
  })

  it('rejects negative or non-numeric counts instead of displaying them', () => {
    const result = parseStayScore(
      { ...base, stay_score: 70, approvals: -5, denials: 'many', data_kind: 'uscis' },
      'Example Corp',
    )
    expect(result.approvals).toBeNull()
    expect(result.denials).toBeNull()
  })
})
