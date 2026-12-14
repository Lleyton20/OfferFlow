import { apiFetch } from './client'

export type Confidence = 'early signal' | 'solid' | 'strong'

export interface TruthConsent {
  opted_in: boolean
  share_school_type: boolean
  share_f1: boolean
  school_type: string | null
  f1: boolean | null
  outcomes_contributed: number
  updated_at: string | null
}

export interface TruthConsentInput {
  opted_in: boolean
  share_school_type: boolean
  share_f1: boolean
  school_type: string | null
  f1: boolean | null
}

export function getTruthConsent(): Promise<TruthConsent> {
  return apiFetch('/truth/consent')
}

/** Opting in derives anonymized events from your applications; opting out
 * deletes them immediately. */
export function putTruthConsent(input: TruthConsentInput): Promise<TruthConsent> {
  return apiFetch('/truth/consent', { method: 'PUT', body: JSON.stringify(input) })
}

export interface MyContribution {
  opted_in: boolean
  outcomes_contributed: number
  unlocked: boolean
}

export function getMyContribution(): Promise<MyContribution> {
  return apiFetch('/truth/my-contribution')
}

export interface CompanySearchItem {
  company: string
  company_normalized: string
  suppressed: boolean
  contributors_range: string | null
  contributors: number | null
  applications: number | null
  sample: boolean
}

export interface CompanySearchResponse {
  results: CompanySearchItem[]
  count: number
}

export function searchTruthCompanies(
  q: string,
  includeSample = false,
): Promise<CompanySearchResponse> {
  const params = new URLSearchParams({ q, include_sample: String(includeSample) })
  return apiFetch(`/truth/search?${params.toString()}`)
}

export interface TruthFunnel {
  applied: number
  online_assessment: number
  recruiter_screen: number
  technical_interview: number
  final_round: number
  offer: number
  rejected: number
}

/** Rates are fractions 0-1. When `suppressed` is true (fewer than 5 distinct
 * contributors) every count and rate is null. */
export interface CompanyStats {
  company: string
  company_normalized: string
  season: string | null
  track: string | null
  suppressed: boolean
  contributors_range: string | null
  contributors: number | null
  applications: number | null
  response_rate: number | null
  oa_rate: number | null
  interview_rate: number | null
  offer_rate: number | null
  median_days_to_response: number | null
  f1_interview_rate: number | null
  f1_suppressed: boolean
  funnel: TruthFunnel | null
  confidence: Confidence | null
  sample: boolean
}

export function getCompanyStats(
  company: string,
  includeSample = false,
): Promise<CompanyStats> {
  const params = new URLSearchParams({ include_sample: String(includeSample) })
  return apiFetch(`/truth/company/${encodeURIComponent(company)}?${params.toString()}`)
}
