import type { EcosystemProgram, EcosystemTrack } from '../data/ecosystem'

export const TRACK_LABELS: Record<EcosystemTrack, string> = {
  swe: 'Software Engineering',
  'data-science': 'Data Science',
  'ml-ai': 'ML / AI',
  security: 'Security',
  product: 'Product',
  'f1-visa': 'F-1 Visa',
}

export const ALL_TRACKS = Object.keys(TRACK_LABELS) as EcosystemTrack[]

export function trackLabel(track: string): string {
  return TRACK_LABELS[track as EcosystemTrack] ?? track
}

/** Whole-percent completion, clamped so stale progress rows can't exceed 100%. */
export function roadmapPercent(completed: number, total: number): number {
  if (total <= 0) return 0
  return Math.min(100, Math.max(0, Math.round((completed / total) * 100)))
}

export interface ProgramFilters {
  track?: EcosystemTrack | ''
  identity?: string
  mentorshipOnly?: boolean
}

export function filterPrograms(
  programs: EcosystemProgram[],
  { track = '', identity = '', mentorshipOnly = false }: ProgramFilters,
): EcosystemProgram[] {
  return programs.filter((program) => {
    if (track && !program.tracks.includes(track)) return false
    if (identity && !program.identities.includes(identity)) return false
    if (mentorshipOnly && !program.mentorship) return false
    return true
  })
}

/** Every identity tag used in the directory, alphabetical, for the filter select. */
export function programIdentities(programs: EcosystemProgram[]): string[] {
  return [...new Set(programs.flatMap((program) => program.identities))].sort((a, b) =>
    a.localeCompare(b),
  )
}

/** "$1,200" for whole dollars, "$1,200.50" when there are cents. */
export function formatMoneyCents(cents: number): string {
  const dollars = cents / 100
  return dollars.toLocaleString('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: cents % 100 === 0 ? 0 : 2,
    maximumFractionDigits: 2,
  })
}

/** Parse a dollars form field into integer cents; null when blank/invalid/non-positive. */
export function dollarsToCents(value: string): number | null {
  const cleaned = value.trim().replace(/[$,]/g, '')
  if (!cleaned) return null
  const dollars = Number(cleaned)
  if (!Number.isFinite(dollars) || dollars <= 0) return null
  return Math.round(dollars * 100)
}

export function centsToDollarsInput(cents: number | null | undefined): string {
  if (cents == null) return ''
  return String(cents / 100)
}

/**
 * Cohort season slug for a start date, mirroring the backend
 * (housing_service.season_for_date): December belongs to the winter that
 * ends the following year, so 2026-12-15 -> winter-2027.
 */
export function seasonForDate(isoDate: string): string | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate)
  if (!match) return null
  const year = Number(match[1])
  const month = Number(match[2])
  if (month < 1 || month > 12) return null
  if (month === 12) return `winter-${year + 1}`
  if (month <= 2) return `winter-${year}`
  if (month <= 5) return `spring-${year}`
  if (month <= 8) return `summer-${year}`
  return `fall-${year}`
}

/** "2027-06-01" -> "Jun 1, 2027" without timezone drift; passes through anything else. */
export function formatIsoDate(value: string | null | undefined): string {
  if (!value) return ''
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value)
  if (!match) return value
  const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]))
  return date.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
}

/** Split a comma-separated form field into trimmed, de-duplicated entries. */
export function parseListInput(value: string): string[] {
  const seen = new Set<string>()
  const items: string[] = []
  for (const part of value.split(',')) {
    const item = part.trim()
    if (item && !seen.has(item.toLowerCase())) {
      seen.add(item.toLowerCase())
      items.push(item)
    }
  }
  return items
}

const BREAKDOWN_LABELS: Record<string, string> = {
  date_overlap: 'Date overlap',
  budget: 'Budget',
  sleep_schedule: 'Sleep schedule',
  cleanliness: 'Cleanliness',
  guests: 'Guests',
  languages: 'Languages',
  school: 'School',
}

export function breakdownLabel(key: string): string {
  return BREAKDOWN_LABELS[key] ?? key.replace(/_/g, ' ')
}

/** Max points per match-score component (backend housing_service scoring). */
export const BREAKDOWN_MAX: Record<string, number> = {
  date_overlap: 30,
  budget: 20,
  sleep_schedule: 15,
  cleanliness: 10,
  guests: 10,
  languages: 10,
  school: 5,
}
