import type {
  NotificationPreferences,
  NotificationPreferencesInput,
  WhatsAppOptInStatus,
} from '../api/notifications'

/** Mirror of the backend phone rules (app/schemas/notifications.py):
 * explicit international numbers, plus bare 10-digit / 1-prefixed US
 * numbers. Returns the E.164 form, '' for blank, or null when invalid —
 * never guesses a country code for anything else. */
export function normalizePhoneNumber(raw: string): string | null {
  const cleaned = raw.replace(/[\s().-]+/g, '')
  if (!cleaned) return ''
  if (cleaned.startsWith('+')) {
    const digits = cleaned.slice(1)
    if (!/^\d+$/.test(digits) || digits.length < 7 || digits.length > 15 || digits.startsWith('0')) {
      return null
    }
    return `+${digits}`
  }
  if (!/^\d+$/.test(cleaned)) return null
  if (cleaned.length === 10) return `+1${cleaned}`
  if (cleaned.length === 11 && cleaned.startsWith('1')) return `+${cleaned}`
  return null
}

export function phoneError(raw: string, whatsappEnabled: boolean): string | null {
  const normalized = normalizePhoneNumber(raw)
  if (normalized === null) {
    return 'Enter a valid number with country code, e.g. +1 312 555 0142.'
  }
  if (whatsappEnabled && normalized === '') {
    return 'Add a phone number before turning on WhatsApp notifications.'
  }
  return null
}

const TIME_RE = /^([01]\d|2[0-3]):[0-5]\d$/

export function quietHoursError(
  enabled: boolean,
  start: string | null,
  end: string | null,
): string | null {
  if (!enabled) return null
  if (!start || !end || !TIME_RE.test(start) || !TIME_RE.test(end)) {
    return 'Set both a quiet-hours start and end time.'
  }
  if (start === end) return "Quiet-hours start and end can't be the same time."
  return null
}

/** Honest status copy: pending means "saved, not verified, nothing sent". */
export function whatsappStatusLabel(status: WhatsAppOptInStatus, sendingLive: boolean): string {
  if (status === 'verified') return 'WhatsApp verified'
  if (status === 'pending') {
    return sendingLive
      ? 'Verification pending — confirm the code we send to finish opting in.'
      : 'Saved as pending — WhatsApp sending is not live yet, so no verification message has been sent.'
  }
  return 'Not opted in'
}

export function toInput(prefs: NotificationPreferences): NotificationPreferencesInput {
  return {
    email_enabled: prefs.email_enabled,
    whatsapp_enabled: prefs.whatsapp_enabled,
    in_app_enabled: prefs.in_app_enabled,
    category_deadlines: prefs.category_deadlines,
    category_new_matches: prefs.category_new_matches,
    category_visa_news: prefs.category_visa_news,
    category_weekly_summary: prefs.category_weekly_summary,
    category_referral_requests: prefs.category_referral_requests,
    quiet_hours_enabled: prefs.quiet_hours_enabled,
    quiet_hours_start: prefs.quiet_hours_start,
    quiet_hours_end: prefs.quiet_hours_end,
    timezone: prefs.timezone,
    phone_number: prefs.phone_number,
  }
}

export function inputsEqual(
  a: NotificationPreferencesInput,
  b: NotificationPreferencesInput,
): boolean {
  return (Object.keys(a) as (keyof NotificationPreferencesInput)[]).every(
    (key) => a[key] === b[key],
  )
}
