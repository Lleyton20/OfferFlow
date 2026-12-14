import { describe, expect, it } from 'vitest'
import type { NotificationPreferences } from '../api/notifications'
import {
  inputsEqual,
  normalizePhoneNumber,
  phoneError,
  quietHoursError,
  toInput,
  whatsappStatusLabel,
} from './notificationPrefs'

describe('phone normalization', () => {
  it('normalizes international and US numbers to E.164', () => {
    expect(normalizePhoneNumber('+263 77 123 4567')).toBe('+263771234567')
    expect(normalizePhoneNumber('+1 (312) 555-0142')).toBe('+13125550142')
    expect(normalizePhoneNumber('312 555 0142')).toBe('+13125550142')
    expect(normalizePhoneNumber('1-312-555-0142')).toBe('+13125550142')
    expect(normalizePhoneNumber('  ')).toBe('')
  })

  it('rejects numbers it would have to guess at', () => {
    expect(normalizePhoneNumber('123')).toBeNull()
    expect(normalizePhoneNumber('not-a-number')).toBeNull()
    expect(normalizePhoneNumber('+0123456789')).toBeNull()
    expect(normalizePhoneNumber('+1234567890123456')).toBeNull()
  })

  it('requires a number only when WhatsApp is on', () => {
    expect(phoneError('', true)).toContain('Add a phone number')
    expect(phoneError('', false)).toBeNull()
    expect(phoneError('123', false)).toContain('valid number')
    expect(phoneError('+13125550142', true)).toBeNull()
  })
})

describe('quiet hours', () => {
  it('allows overnight windows and disabled state', () => {
    expect(quietHoursError(true, '22:00', '07:00')).toBeNull()
    expect(quietHoursError(false, null, null)).toBeNull()
  })

  it('rejects missing or identical times', () => {
    expect(quietHoursError(true, '22:00', null)).toContain('both')
    expect(quietHoursError(true, '22:00', '22:00')).toContain('same')
    expect(quietHoursError(true, '25:00', '07:00')).toContain('both')
  })
})

describe('honest WhatsApp status copy', () => {
  it('never implies a pending number was verified or messaged', () => {
    const label = whatsappStatusLabel('pending', false)
    expect(label).toContain('not live yet')
    expect(label).toContain('no verification message has been sent')
    expect(whatsappStatusLabel('not_opted_in', false)).toBe('Not opted in')
    expect(whatsappStatusLabel('verified', true)).toBe('WhatsApp verified')
  })
})

describe('input mapping', () => {
  const prefs: NotificationPreferences = {
    email_enabled: true,
    whatsapp_enabled: true,
    in_app_enabled: true,
    category_deadlines: true,
    category_new_matches: true,
    category_visa_news: false,
    category_weekly_summary: true,
    category_referral_requests: true,
    quiet_hours_enabled: true,
    quiet_hours_start: '22:00',
    quiet_hours_end: '07:00',
    timezone: 'America/Chicago',
    phone_number: '+13125550142',
    whatsapp_opt_in_status: 'pending',
    whatsapp_sending_live: false,
    updated_at: '2026-12-14T00:00:00Z',
  }

  it('strips server-derived fields from the payload', () => {
    const input = toInput(prefs)
    expect(input).not.toHaveProperty('whatsapp_opt_in_status')
    expect(input).not.toHaveProperty('whatsapp_sending_live')
    expect(input.phone_number).toBe('+13125550142')
    expect(inputsEqual(input, toInput(prefs))).toBe(true)
    expect(inputsEqual(input, { ...input, email_enabled: false })).toBe(false)
  })
})
