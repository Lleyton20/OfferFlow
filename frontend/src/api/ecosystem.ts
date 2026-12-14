import type { EcosystemTrack } from '../data/ecosystem'
import { ApiError, apiFetch } from './client'

export interface RoadmapStepProgress {
  roadmap_id: string
  step_id: string
  completed_at: string
}

export interface RoadmapProgress {
  progress: RoadmapStepProgress[]
  counts: Record<string, number>
  total_completed: number
}

export interface RoadmapStepUpdate {
  roadmap_id: string
  step_id: string
  completed: boolean
  completed_at: string | null
}

export function getRoadmapProgress(): Promise<RoadmapProgress> {
  return apiFetch('/ecosystem/roadmap-progress')
}

export function setRoadmapStep(
  roadmapId: string,
  stepId: string,
  completed: boolean,
): Promise<RoadmapStepUpdate> {
  return apiFetch(
    `/ecosystem/roadmap-progress/${encodeURIComponent(roadmapId)}/${encodeURIComponent(stepId)}`,
    { method: 'PUT', body: JSON.stringify({ completed }) },
  )
}

export interface MentorProfile {
  id: number
  display_name: string
  school_or_company: string | null
  tracks: string[]
  identities: string[]
  f1_experience: boolean
  contact_preference: string | null
  bio: string | null
  is_active: boolean
  is_me: boolean
  created_at: string
  updated_at: string
}

export interface MentorProfileInput {
  display_name: string
  school_or_company: string | null
  tracks: EcosystemTrack[]
  identities: string[]
  f1_experience: boolean
  contact_preference: string | null
  bio: string | null
  is_active: boolean
}

export interface MentorFilters {
  track?: EcosystemTrack | ''
  f1?: boolean
}

export function listMentors({ track = '', f1 = false }: MentorFilters = {}): Promise<{
  mentors: MentorProfile[]
  count: number
}> {
  const params = new URLSearchParams()
  if (track) params.set('track', track)
  if (f1) params.set('f1', 'true')
  const query = params.toString()
  return apiFetch(`/ecosystem/mentors${query ? `?${query}` : ''}`)
}

/** The caller's own mentor profile, or null when they never created one (API 404). */
export async function getMyMentorProfile(): Promise<MentorProfile | null> {
  try {
    return await apiFetch<MentorProfile>('/ecosystem/mentors/me')
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return null
    throw err
  }
}

export function upsertMyMentorProfile(data: MentorProfileInput): Promise<MentorProfile> {
  return apiFetch('/ecosystem/mentors/me', { method: 'POST', body: JSON.stringify(data) })
}

/** Opt out of the directory; the profile and its requests are kept server-side. */
export function deactivateMyMentorProfile(): Promise<MentorProfile> {
  return apiFetch('/ecosystem/mentors/me', { method: 'DELETE' })
}

export type MentorRequestStatus = 'pending' | 'accepted' | 'declined'

export interface MentorRequest {
  id: number
  mentor_profile_id: number
  mentor_display_name: string
  requester_name: string
  direction: 'sent' | 'received'
  message: string
  status: MentorRequestStatus
  created_at: string
  updated_at: string
}

export function requestMentor(mentorId: number, message: string): Promise<MentorRequest> {
  return apiFetch(`/ecosystem/mentors/${mentorId}/request`, {
    method: 'POST',
    body: JSON.stringify({ message }),
  })
}

export function getMentorRequests(): Promise<{
  sent: MentorRequest[]
  received: MentorRequest[]
}> {
  return apiFetch('/ecosystem/mentor-requests')
}

export function updateMentorRequest(
  requestId: number,
  status: 'accepted' | 'declined',
): Promise<MentorRequest> {
  return apiFetch(`/ecosystem/mentor-requests/${requestId}`, {
    method: 'PATCH',
    body: JSON.stringify({ status }),
  })
}
