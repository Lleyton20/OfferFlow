import { describe, expect, it } from 'vitest'
import { PROGRAMS } from '../data/ecosystem'
import {
  dollarsToCents,
  filterPrograms,
  formatMoneyCents,
  parseListInput,
  programIdentities,
  roadmapPercent,
  seasonForDate,
} from './hub'

describe('roadmapPercent', () => {
  it('rounds and clamps', () => {
    expect(roadmapPercent(0, 8)).toBe(0)
    expect(roadmapPercent(3, 8)).toBe(38)
    expect(roadmapPercent(8, 8)).toBe(100)
    expect(roadmapPercent(12, 8)).toBe(100)
    expect(roadmapPercent(1, 0)).toBe(0)
  })
})

describe('filterPrograms', () => {
  it('filters by track, identity, and mentorship together', () => {
    const all = filterPrograms(PROGRAMS, {})
    expect(all.length).toBe(PROGRAMS.length)

    const swe = filterPrograms(PROGRAMS, { track: 'swe' })
    expect(swe.length).toBeGreaterThan(0)
    expect(swe.every((p) => p.tracks.includes('swe'))).toBe(true)

    const blackMentorship = filterPrograms(PROGRAMS, { identity: 'Black', mentorshipOnly: true })
    expect(blackMentorship.map((p) => p.id)).toContain('colorstack')
    expect(blackMentorship.every((p) => p.mentorship && p.identities.includes('Black'))).toBe(true)
    // AfroTech is Black-focused but not a mentorship program.
    expect(blackMentorship.map((p) => p.id)).not.toContain('afrotech')
  })

  it('collects sorted unique identities', () => {
    const identities = programIdentities(PROGRAMS)
    expect(identities).toContain('Black')
    expect(identities).toContain('All students')
    expect(new Set(identities).size).toBe(identities.length)
    expect([...identities].sort((a, b) => a.localeCompare(b))).toEqual(identities)
  })
})

describe('money helpers', () => {
  it('formats cents as dollars', () => {
    expect(formatMoneyCents(120000)).toBe('$1,200')
    expect(formatMoneyCents(120050)).toBe('$1,200.50')
  })

  it('parses dollar inputs and rejects junk', () => {
    expect(dollarsToCents('1200')).toBe(120000)
    expect(dollarsToCents('$1,200.50')).toBe(120050)
    expect(dollarsToCents('')).toBeNull()
    expect(dollarsToCents('abc')).toBeNull()
    expect(dollarsToCents('0')).toBeNull()
    expect(dollarsToCents('-5')).toBeNull()
  })
})

describe('seasonForDate', () => {
  it('mirrors the backend cohort seasons, including December rollover', () => {
    expect(seasonForDate('2027-06-01')).toBe('summer-2027')
    expect(seasonForDate('2027-01-15')).toBe('winter-2027')
    expect(seasonForDate('2026-12-15')).toBe('winter-2027')
    expect(seasonForDate('2027-09-01')).toBe('fall-2027')
    expect(seasonForDate('2027-04-01')).toBe('spring-2027')
    expect(seasonForDate('not-a-date')).toBeNull()
  })
})

describe('parseListInput', () => {
  it('trims, drops blanks, and de-duplicates case-insensitively', () => {
    expect(parseListInput('English, Shona , english,, French')).toEqual([
      'English',
      'Shona',
      'French',
    ])
    expect(parseListInput('')).toEqual([])
  })
})
