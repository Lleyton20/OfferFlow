import { apiFetch } from './client'

export type WhatsAppOptInStatus = 'not_opted_in' | 'pending' | 'verified'

export interface NotificationPreferences {
  email_enabled: boolean
  whatsapp_enabled: boolean
  in_app_enabled: boolean
  category_deadlines: boolean
  category_new_matches: boolean
  category_visa_news: boolean
  category_weekly_summary: boolean
  category_referral_requests: boolean
  quiet_hours_enabled: boolean
  quiet_hours_start: string | null
  quiet_hours_end: string | null
  timezone: string
  /** The signed-in user's own number; never shown anywhere public. */
  phone_number: string | null
  whatsapp_opt_in_status: WhatsAppOptInStatus
  /** False until a WhatsApp provider is configured — nothing is sent yet. */
  whatsapp_sending_live: boolean
  updated_at: string | null
}

/** Full-replace payload. Opt-in status is server-derived and deliberately
 * not sendable: the client cannot claim a number is verified. */
export type NotificationPreferencesInput = Omit<
  NotificationPreferences,
  'whatsapp_opt_in_status' | 'whatsapp_sending_live' | 'updated_at'
>

export function getNotificationPreferences(): Promise<NotificationPreferences> {
  return apiFetch('/notifications/preferences')
}

export function putNotificationPreferences(
  input: NotificationPreferencesInput,
): Promise<NotificationPreferences> {
  return apiFetch('/notifications/preferences', {
    method: 'PUT',
    body: JSON.stringify(input),
  })
}
