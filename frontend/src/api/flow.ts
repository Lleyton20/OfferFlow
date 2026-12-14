import type { JobPosting } from '../types/job'
import { apiFetch } from './client'

export type SkipReason =
  | 'not_my_track'
  | 'location'
  | 'company'
  | 'sponsorship_concern'
  | 'already_applied_elsewhere'
  | 'other'

export interface FlowStayScore {
  /** 0-100, or null when the company is not in the H-1B dataset. */
  score: number | null
  label: string
  evidence: string | null
}

export interface FlowProjectPick {
  name: string
  reason: string
}

export interface FlowCard {
  job: JobPosting
  score: number
  reasons: string[]
  stay_score: FlowStayScore
  project_picks: FlowProjectPick[]
  /** Honest prompt shown instead of picks when no projects are on file. */
  projects_prompt: string | null
  /** Template draft from real profile fields, or the user's edited text. */
  draft_answer: string
  draft_edited: boolean
}

export interface FlowQueue {
  fresh_window_days: number
  generated_at: string
  skip_reasons: { value: SkipReason; label: string }[]
  items: FlowCard[]
}

export interface FlowApproveResult {
  application_id: number
  apply_url: string
  already_approved: boolean
}

export function getFlowQueue(limit = 10): Promise<FlowQueue> {
  return apiFetch(`/flow/queue?limit=${limit}`)
}

export function approveFlowJob(jobId: number): Promise<FlowApproveResult> {
  return apiFetch(`/flow/${jobId}/approve`, { method: 'POST' })
}

export function skipFlowJob(
  jobId: number,
  reason: SkipReason,
): Promise<{ job_id: number; status: 'skipped'; reason: SkipReason }> {
  return apiFetch(`/flow/${jobId}/skip`, {
    method: 'POST',
    body: JSON.stringify({ reason }),
  })
}

export function saveFlowDraft(
  jobId: number,
  draftText: string,
): Promise<{ job_id: number; draft_text: string; draft_edited: boolean }> {
  return apiFetch(`/flow/${jobId}/draft`, {
    method: 'PATCH',
    body: JSON.stringify({ draft_text: draftText }),
  })
}
