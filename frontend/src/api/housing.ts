import { ApiError, apiFetch } from './client'

export type ListingType = 'sublet' | 'room' | 'apartment'
export type SleepSchedule = 'early_bird' | 'night_owl' | 'flexible'
export type GuestsPreference = 'frequent' | 'occasional' | 'rare' | 'no_guests'
export type GenderPreference = 'any' | 'female' | 'male' | 'nonbinary'
export type ConnectionKind = 'roommate' | 'friend'
export type ConnectionStatus = 'pending' | 'accepted' | 'declined' | 'blocked'

export interface Listing {
  id: number
  owner_id: number
  owner_name: string
  is_mine: boolean
  city: string
  neighborhood: string | null
  listing_type: ListingType
  price_cents: number
  available_from: string
  available_to: string | null
  furnished: boolean
  transit_notes: string | null
  photo_url: string | null
  contact_preference: string | null
  contact_visible: boolean
  contact_hint: string | null
  contact_public: boolean
  description: string | null
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface ListingInput {
  city: string
  neighborhood: string | null
  listing_type: ListingType
  price_cents: number
  available_from: string
  available_to: string | null
  furnished: boolean
  transit_notes: string | null
  photo_url: string | null
  contact_preference: string | null
  contact_public: boolean
  description: string | null
  is_active: boolean
}

export interface ListingFilters {
  city?: string
  available_from?: string
  available_to?: string
  max_price_cents?: number | null
  listing_type?: ListingType | ''
  furnished?: boolean | null
}

export function listListings(filters: ListingFilters = {}): Promise<{
  listings: Listing[]
  count: number
}> {
  const params = new URLSearchParams()
  if (filters.city) params.set('city', filters.city)
  if (filters.available_from) params.set('available_from', filters.available_from)
  if (filters.available_to) params.set('available_to', filters.available_to)
  if (filters.max_price_cents) params.set('max_price_cents', String(filters.max_price_cents))
  if (filters.listing_type) params.set('listing_type', filters.listing_type)
  if (filters.furnished != null) params.set('furnished', String(filters.furnished))
  const query = params.toString()
  return apiFetch(`/housing/listings${query ? `?${query}` : ''}`)
}

export function myListings(): Promise<{ listings: Listing[]; count: number }> {
  return apiFetch('/housing/listings/mine')
}

export function createListing(data: ListingInput): Promise<Listing> {
  return apiFetch('/housing/listings', { method: 'POST', body: JSON.stringify(data) })
}

export function updateListing(id: number, data: Partial<ListingInput>): Promise<Listing> {
  return apiFetch(`/housing/listings/${id}`, { method: 'PATCH', body: JSON.stringify(data) })
}

export function deleteListing(id: number): Promise<void> {
  return apiFetch(`/housing/listings/${id}`, { method: 'DELETE' })
}

export interface RoommateProfile {
  id: number
  user_id: number
  display_name: string
  is_me: boolean
  city: string
  company: string | null
  start_date: string
  end_date: string
  budget_max_cents: number | null
  sleep_schedule: SleepSchedule | null
  cleanliness: number | null
  guests_preference: GuestsPreference | null
  gender_preference: GenderPreference
  languages: string[]
  school: string | null
  bio: string | null
  contact_preference: string | null
  contact_visible: boolean
  cohort_visible: boolean
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface RoommateProfileInput {
  display_name: string | null
  city: string
  company: string | null
  start_date: string
  end_date: string
  budget_max_cents: number | null
  sleep_schedule: SleepSchedule | null
  cleanliness: number | null
  guests_preference: GuestsPreference | null
  gender_preference: GenderPreference
  languages: string[]
  school: string | null
  bio: string | null
  contact_preference: string | null
  cohort_visible: boolean
  is_active: boolean
}

/** The caller's own roommate profile, or null when they never created one (API 404). */
export async function getMyRoommateProfile(): Promise<RoommateProfile | null> {
  try {
    return await apiFetch<RoommateProfile>('/housing/roommates/me')
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return null
    throw err
  }
}

export function upsertMyRoommateProfile(data: RoommateProfileInput): Promise<RoommateProfile> {
  return apiFetch('/housing/roommates/me', { method: 'POST', body: JSON.stringify(data) })
}

export function updateMyRoommateProfile(
  data: Partial<RoommateProfileInput>,
): Promise<RoommateProfile> {
  return apiFetch('/housing/roommates/me', { method: 'PATCH', body: JSON.stringify(data) })
}

/** Opt out of matches/cohorts; the profile is kept server-side for rejoining. */
export function deactivateMyRoommateProfile(): Promise<RoommateProfile> {
  return apiFetch('/housing/roommates/me', { method: 'DELETE' })
}

export interface RoommateMatch {
  profile: RoommateProfile
  score: number
  breakdown: Record<string, number>
  reasons: string[]
  overlap_days: number
}

export function getRoommateMatches(): Promise<{ matches: RoommateMatch[]; count: number }> {
  return apiFetch('/housing/roommates/matches')
}

export interface Connection {
  id: number
  requester_id: number
  recipient_id: number
  other_user_id: number
  other_name: string
  direction: 'sent' | 'received'
  kind: ConnectionKind
  message: string
  status: ConnectionStatus
  created_at: string
  updated_at: string
}

export function listConnections(): Promise<{ sent: Connection[]; received: Connection[] }> {
  return apiFetch('/housing/connections')
}

export function createConnection(data: {
  recipient_id: number
  kind: ConnectionKind
  message: string
}): Promise<Connection> {
  return apiFetch('/housing/connections', { method: 'POST', body: JSON.stringify(data) })
}

export function respondToConnection(
  connectionId: number,
  status: 'accepted' | 'declined',
): Promise<Connection> {
  return apiFetch(`/housing/connections/${connectionId}`, {
    method: 'PATCH',
    body: JSON.stringify({ status }),
  })
}

export function blockConnection(connectionId: number): Promise<Connection> {
  return apiFetch(`/housing/connections/${connectionId}/block`, { method: 'POST' })
}

export interface CohortMember {
  user_id: number
  display_name: string
  is_me: boolean
  company: string | null
  school: string | null
  start_date: string
  end_date: string
}

export interface CohortPost {
  id: number
  author_id: number
  author_name: string
  is_mine: boolean
  city: string
  season: string
  title: string
  body: string
  event_date: string | null
  created_at: string
}

export interface Cohort {
  city: string
  season: string
  members: CohortMember[]
  member_count: number
  posts: CohortPost[]
  post_count: number
}

export function getCohort(city: string, season: string): Promise<Cohort> {
  return apiFetch(`/housing/cohorts/${encodeURIComponent(city)}/${encodeURIComponent(season)}`)
}

export function createCohortPost(
  city: string,
  season: string,
  data: { title: string; body: string; event_date: string | null },
): Promise<CohortPost> {
  return apiFetch(
    `/housing/cohorts/${encodeURIComponent(city)}/${encodeURIComponent(season)}/posts`,
    { method: 'POST', body: JSON.stringify(data) },
  )
}
