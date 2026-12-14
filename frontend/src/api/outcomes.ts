import { apiFetch } from './client'

export type OutcomeType = 'offer' | 'internship'
export type OutcomeStatus = 'visible' | 'flagged' | 'hidden'

export interface OutcomeWin {
  id: number
  /** Null for anonymous posts — the name is never stored or sent. */
  display_name: string | null
  is_anonymous: boolean
  school: string
  company: string
  role: string
  season: string
  outcome_type: OutcomeType
  note: string | null
  created_at: string
}

export interface MyOutcomeWin extends OutcomeWin {
  status: OutcomeStatus
  updated_at: string
}

export interface OutcomeWinInput {
  display_name: string | null
  is_anonymous: boolean
  school: string
  company: string
  role: string
  season: string
  outcome_type: OutcomeType
  note: string | null
}

export interface OutcomeList {
  items: OutcomeWin[]
  count: number
}

/** Public wall — no account needed. */
export function getOutcomes(limit = 60): Promise<OutcomeList> {
  return apiFetch(`/outcomes?limit=${limit}`)
}

export function getMyOutcomes(): Promise<MyOutcomeWin[]> {
  return apiFetch('/outcomes/mine')
}

export function createOutcome(input: OutcomeWinInput): Promise<MyOutcomeWin> {
  return apiFetch('/outcomes', { method: 'POST', body: JSON.stringify(input) })
}

export function updateOutcome(id: number, input: OutcomeWinInput): Promise<MyOutcomeWin> {
  return apiFetch(`/outcomes/${id}`, { method: 'PATCH', body: JSON.stringify(input) })
}

export function deleteOutcome(id: number): Promise<void> {
  return apiFetch(`/outcomes/${id}`, { method: 'DELETE' })
}

export function flagOutcome(id: number, reason?: string): Promise<{ id: number; status: 'flagged' }> {
  return apiFetch(`/outcomes/${id}/flag`, {
    method: 'POST',
    body: JSON.stringify({ reason: reason ?? null }),
  })
}
