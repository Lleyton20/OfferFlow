export interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  created_at: string
  /** How an assistant reply was produced; only set on the send response. */
  mode?: 'deterministic' | 'ai' | null
}
