import type { Confidence } from './truth'
import { apiFetch } from './client'

// --- Referral pledges --------------------------------------------------------

export interface Pledge {
  id: number
  company: string
  company_normalized: string
  role_area: string
  slots_total: number
  slots_used: number
  slots_remaining: number
  notes: string | null
  is_active: boolean
  /** Display name only — never an email or user id. */
  pledger_name: string
  is_mine: boolean
  created_at: string
}

export interface PledgeListResponse {
  results: Pledge[]
  count: number
}

export function getPledges(company?: string, includeFull = false): Promise<PledgeListResponse> {
  const params = new URLSearchParams({ include_full: String(includeFull) })
  if (company?.trim()) params.set('company', company.trim())
  return apiFetch(`/referrals/pledges?${params.toString()}`)
}

export interface PledgeInput {
  company: string
  role_area: string
  slots_total: number
  notes: string | null
}

export function createPledge(input: PledgeInput): Promise<Pledge> {
  return apiFetch('/referrals/pledges', { method: 'POST', body: JSON.stringify(input) })
}

export function deletePledge(pledgeId: number): Promise<void> {
  return apiFetch(`/referrals/pledges/${pledgeId}`, { method: 'DELETE' })
}

// --- Referral requests -------------------------------------------------------

export type RequestStatus = 'pending' | 'accepted' | 'declined' | 'completed'

export interface ReferralRequest {
  id: number
  pledge_id: number
  company: string
  role_area: string
  message: string
  resume_url: string | null
  status: RequestStatus
  /** The other party's display name. Never an email or user id. */
  counterpart_name: string
  created_at: string
  updated_at: string
}

export interface ReferralRequestsResponse {
  sent: ReferralRequest[]
  received: ReferralRequest[]
}

export function createReferralRequest(
  pledgeId: number,
  input: { message: string; resume_url: string | null },
): Promise<ReferralRequest> {
  return apiFetch(`/referrals/pledges/${pledgeId}/request`, {
    method: 'POST',
    body: JSON.stringify(input),
  })
}

export function getReferralRequests(): Promise<ReferralRequestsResponse> {
  return apiFetch('/referrals/requests')
}

export function respondToRequest(
  requestId: number,
  status: 'accepted' | 'declined' | 'completed',
): Promise<ReferralRequest> {
  return apiFetch(`/referrals/requests/${requestId}`, {
    method: 'PATCH',
    body: JSON.stringify({ status }),
  })
}

// --- CPT employer database ---------------------------------------------------

/** Rates are fractions 0-1. When `suppressed` is true (fewer than 5 distinct
 * contributors) every count and rate is null. */
export interface CptCompany {
  company: string
  company_normalized: string
  suppressed: boolean
  contributors_range: string | null
  contributors: number | null
  reports: number | null
  cpt_acceptance_rate: number | null
  opt_acceptance_rate: number | null
  opt_suppressed: boolean
  confidence: Confidence | null
}

export interface CptSearchResponse {
  results: CptCompany[]
  count: number
}

export function searchCptCompanies(q: string): Promise<CptSearchResponse> {
  const params = new URLSearchParams({ q })
  return apiFetch(`/referrals/cpt/search?${params.toString()}`)
}

export interface CptReportInput {
  company: string
  cpt_accepted: boolean
  /** Null = don't know / not answering for OPT. */
  opt_accepted: boolean | null
  /** Like 'summer-2027'. */
  season: string
  school_type: string | null
}

export interface CptReport {
  company: string
  company_normalized: string
  cpt_accepted: boolean
  opt_accepted: boolean | null
  season: string
  school_type: string | null
  created_at: string
  updated_at: string
}

/** One report per person per company per season — reporting again updates it. */
export function createCptReport(input: CptReportInput): Promise<CptReport> {
  return apiFetch('/referrals/cpt-reports', { method: 'POST', body: JSON.stringify(input) })
}
