import type { Sponsorship, SponsorshipStatus } from '../types/job'
import { apiFetch } from './client'

export type Track = 'swe' | 'ds' | 'ml' | 'security' | 'pm'

export const TRACKS: { value: Track; label: string }[] = [
  { value: 'swe', label: 'Software Engineering' },
  { value: 'ds', label: 'Data Science' },
  { value: 'ml', label: 'ML / AI' },
  { value: 'security', label: 'Security' },
  { value: 'pm', label: 'Product' },
]

export function trackLabel(track: string | null | undefined): string | null {
  return TRACKS.find((t) => t.value === track)?.label ?? null
}

/** Chip classes for a posting's sponsorship classification, matching Discover. */
export const SPONSORSHIP_CHIP: Record<SponsorshipStatus, string> = {
  excluded: 'chip chip-danger',
  friendly: 'chip chip-brand',
  h1b_history: 'chip chip-brand',
  unstated: 'chip chip-neutral',
}

export function sponsorshipTitle(sponsorship: Sponsorship): string {
  return sponsorship.evidence
    ? `Evidence: “${sponsorship.evidence}” — always verify on the posting.`
    : 'The posting does not mention sponsorship — verify before applying.'
}

// --- Visa / policy news ------------------------------------------------------

export type NewsCategory =
  | 'cpt'
  | 'opt'
  | 'stem-opt'
  | 'h1b'
  | 'f1-status'
  | 'visa-bulletin'
  | 'policy'

export const NEWS_CATEGORIES: { value: NewsCategory; label: string }[] = [
  { value: 'cpt', label: 'CPT' },
  { value: 'opt', label: 'OPT' },
  { value: 'stem-opt', label: 'STEM OPT' },
  { value: 'h1b', label: 'H-1B' },
  { value: 'f1-status', label: 'F-1 status' },
  { value: 'visa-bulletin', label: 'Visa bulletin' },
  { value: 'policy', label: 'Policy' },
]

export function newsCategoryLabel(category: string): string {
  return NEWS_CATEGORIES.find((c) => c.value === category)?.label ?? category
}

export interface NewsItem {
  id: number
  source: string
  external_id: string
  title: string
  url: string
  published_at: string
  category: NewsCategory
  summary: string
  who_affected: string[]
  effective_date: string | null
  raw_abstract: string | null
}

export interface NewsListResponse {
  items: NewsItem[]
  count: number
  disclaimer: string
}

export function getNews(category?: NewsCategory, limit = 30): Promise<NewsListResponse> {
  const params = new URLSearchParams({ limit: String(limit) })
  if (category) params.set('category', category)
  return apiFetch(`/intelligence/news?${params.toString()}`)
}

// --- Live openings -----------------------------------------------------------

export interface LiveOpening {
  id: number
  company: string
  title: string
  location: string | null
  url: string
  source: string
  job_type: string
  category: string | null
  track: Track | null
  tags: string[]
  posted_at: string | null
  first_seen_at: string
  sponsorship: Sponsorship
  /** True unless the posting itself excludes F-1/CPT/sponsorship. */
  f1_open: boolean
}

export interface LiveListResponse {
  items: LiveOpening[]
  count: number
  window_days: number
}

export interface LiveFilters {
  track?: Track
  f1Open?: boolean
  limit?: number
}

export function getLiveOpenings(filters: LiveFilters = {}): Promise<LiveListResponse> {
  const params = new URLSearchParams({ limit: String(filters.limit ?? 50) })
  if (filters.track) params.set('track', filters.track)
  if (filters.f1Open !== undefined) params.set('f1_open', String(filters.f1Open))
  return apiFetch(`/intelligence/live?${params.toString()}`)
}

export interface LiveStats {
  openings_today: number
  sources_monitored: number
  last_checked_at: string | null
}

export function getLiveStats(): Promise<LiveStats> {
  return apiFetch('/intelligence/stats')
}

// --- Opportunities -----------------------------------------------------------

export type OpportunityKind = 'scholarship' | 'fellowship' | 'hackathon'

export interface OpportunityEligibility {
  /** 'open' | 'verify' | 'restricted' in the curated catalog. */
  f1?: string
  hbcu?: boolean
  tracks?: string[]
  tags?: string[]
  [key: string]: unknown
}

export interface Opportunity {
  id: number
  kind: OpportunityKind
  name: string
  org: string
  url: string
  deadline: string | null
  deadline_note: string | null
  eligibility: OpportunityEligibility
  amount: string | null
  description: string | null
}

export interface OpportunityListResponse {
  items: Opportunity[]
  count: number
  disclaimer: string
}

export interface OpportunityFilters {
  kind?: OpportunityKind
  f1?: boolean
  hbcu?: boolean
  track?: Track
}

export function getOpportunities(
  filters: OpportunityFilters = {},
): Promise<OpportunityListResponse> {
  const params = new URLSearchParams()
  if (filters.kind) params.set('kind', filters.kind)
  if (filters.f1 !== undefined) params.set('f1', String(filters.f1))
  if (filters.hbcu !== undefined) params.set('hbcu', String(filters.hbcu))
  if (filters.track) params.set('track', filters.track)
  const query = params.toString()
  return apiFetch(`/intelligence/opportunities${query ? `?${query}` : ''}`)
}
