import { API_URL, ApiError } from './client'

/**
 * Public Stay Score lookup: "will this company sponsor me?" in one honest
 * number. `GET /stay-score?company=...` needs no auth, so this deliberately
 * bypasses `apiFetch` (which sends session credentials and treats a 401 as
 * an expired session) and only reuses its base-URL handling.
 */

export interface StayScorePostings {
  /** Active postings classified; equals excluded + friendly + unstated. */
  active: number
  excluded: number
  friendly: number
  unstated: number
}

export interface StayScoreResult {
  /** Company name as queried (trimmed). */
  company: string
  /** Canonical dataset name, or null when the company is unknown. */
  matchedCompany: string | null
  status: 'h1b_history' | 'unknown' | string
  label: string
  evidence: string | null
  /** 0-100, or null when unknown — the backend never guesses a score. */
  stayScore: number | null
  approvals: number | null
  approvalsYear: number | null
  source: string | null
  postings: StayScorePostings
  methodology: string
  cptOptNote: string
  howItWorks: string
  disclaimer: string
}

// The free-tier backend can take up to a minute to wake from a cold start,
// so this public lookup waits longer than the in-app API timeout. The UI
// explains the wait instead of leaving a bare spinner.
export const STAY_SCORE_TIMEOUT_MS = 60_000

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === 'object' && value !== null ? (value as Record<string, unknown>) : {}
}

function asString(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value : null
}

function asCount(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) && value > 0 ? Math.round(value) : 0
}

function asNullableCount(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? Math.round(value) : null
}

/** Tolerant parse: unexpected fields degrade to honest empty values. */
export function parseStayScore(body: unknown, queried: string): StayScoreResult {
  const data = asRecord(body)
  const postings = asRecord(data.postings)
  const rawScore = data.stay_score
  const stayScore =
    typeof rawScore === 'number' && Number.isFinite(rawScore)
      ? Math.max(0, Math.min(100, Math.round(rawScore)))
      : null

  return {
    company: asString(data.company) ?? queried,
    matchedCompany: asString(data.matched_company),
    status: asString(data.status) ?? (stayScore === null ? 'unknown' : 'h1b_history'),
    label:
      asString(data.label) ??
      (stayScore === null ? 'No H-1B history in our dataset' : 'Known H-1B sponsor'),
    evidence: asString(data.evidence),
    stayScore,
    approvals: asNullableCount(data.approvals),
    approvalsYear: asNullableCount(data.approvals_year),
    source: asString(data.source),
    postings: {
      active: asCount(postings.active),
      excluded: asCount(postings.excluded),
      friendly: asCount(postings.friendly),
      unstated: asCount(postings.unstated),
    },
    methodology: asString(data.methodology) ?? '',
    cptOptNote: asString(data.cpt_opt_note) ?? '',
    howItWorks: asString(data.how_it_works) ?? '',
    disclaimer:
      asString(data.disclaimer) ??
      'History is not a guarantee — verify sponsorship on the posting. Not legal advice.',
  }
}

export async function fetchStayScore(company: string): Promise<StayScoreResult> {
  const queried = company.trim()
  const base = API_URL.replace(/\/+$/, '')
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), STAY_SCORE_TIMEOUT_MS)

  let response: Response
  try {
    response = await fetch(`${base}/stay-score?company=${encodeURIComponent(queried)}`, {
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new ApiError(
        0,
        'The server is taking a long time to wake up. Please try again in a moment.',
      )
    }
    throw new ApiError(
      0,
      "Couldn't reach the server. It may be waking up from a cold start — wait a few seconds and try again.",
    )
  } finally {
    clearTimeout(timer)
  }

  if (!response.ok) {
    if (response.status === 429) {
      throw new ApiError(429, 'Too many Stay Score checks from your network. Try again in a little while.')
    }
    let detail = `Request failed with status ${response.status}`
    try {
      const body: unknown = await response.json()
      detail = asString(asRecord(body).detail) ?? detail
    } catch {
      // response had no JSON body
    }
    throw new ApiError(response.status, detail)
  }

  const body: unknown = await response.json().catch(() => null)
  return parseStayScore(body, queried)
}
