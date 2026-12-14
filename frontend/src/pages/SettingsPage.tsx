import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AnimatePresence, motion } from 'motion/react'
import { useState, type FormEvent, type ReactNode } from 'react'
import { updatePreferences } from '../api/auth'
import { describeApiError } from '../api/client'
import {
  getNotificationPreferences,
  putNotificationPreferences,
  type NotificationPreferencesInput,
} from '../api/notifications'
import { createToken, getTokens, revokeToken } from '../api/tokens'
import { getTruthConsent, putTruthConsent, type TruthConsentInput } from '../api/truth'
import { AppHeader } from '../components/AppHeader'
import { KeywordEditor } from '../components/KeywordEditor'
import { PageHeader } from '../components/PageHeader'
import { Switch } from '../components/Switch'
import { useToast } from '../components/useToast'
import { useAuth } from '../context/useAuth'
import {
  inputsEqual,
  normalizePhoneNumber,
  phoneError,
  quietHoursError,
  toInput,
  whatsappStatusLabel,
} from '../lib/notificationPrefs'
import { timeAgo } from '../lib/time'
import type { CreatedApiToken } from '../types/token'

const EXTENSION_GUIDE = 'https://github.com/Lleyton20/OfferFlow/tree/main/extension#install'

function Section({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return (
    <motion.section
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35, ease: [0.2, 0.8, 0.2, 1] }}
      className="card grid gap-5 p-6 md:grid-cols-[14rem_1fr]"
    >
      <div>
        <h2 className="text-sm font-semibold text-ink">{title}</h2>
        <p className="mt-1 text-sm text-muted">{description}</p>
      </div>
      <div className="min-w-0">{children}</div>
    </motion.section>
  )
}

function NewTokenNotice({ token, onDone }: { token: CreatedApiToken; onDone: () => void }) {
  const [copied, setCopied] = useState(false)

  async function copy() {
    await navigator.clipboard.writeText(token.token)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  return (
    <motion.div
      initial={{ opacity: 0, height: 0 }}
      animate={{ opacity: 1, height: 'auto' }}
      exit={{ opacity: 0, height: 0 }}
      className="overflow-hidden"
    >
      <div className="mb-4 rounded-lg border border-brand-200 bg-brand-50 p-4">
        <p className="text-sm font-medium text-brand-900">Copy your token now. It won't be shown again.</p>
        <div className="mt-3 flex gap-2">
          <code className="input min-w-0 flex-1 truncate bg-surface font-mono text-xs leading-5">{token.token}</code>
          <button onClick={copy} className="btn btn-primary btn-sm shrink-0">
            {copied ? 'Copied ✓' : 'Copy'}
          </button>
        </div>
        <p className="mt-3 text-xs text-brand-800">
          Paste it into the OfferFlow extension's settings.{' '}
          <button onClick={onDone} className="font-medium underline underline-offset-2">
            Done
          </button>
        </p>
      </div>
    </motion.div>
  )
}

function TruthSharingSection() {
  const queryClient = useQueryClient()
  const toast = useToast()
  const consent = useQuery({
    queryKey: ['truth-consent'],
    queryFn: getTruthConsent,
    retry: false,
  })
  // Local edits overlay the saved consent; null means "showing saved values".
  const [edits, setEdits] = useState<TruthConsentInput | null>(null)
  const form: TruthConsentInput = edits ?? {
    opted_in: consent.data?.opted_in ?? false,
    share_school_type: consent.data?.share_school_type ?? false,
    share_f1: consent.data?.share_f1 ?? false,
    school_type: consent.data?.school_type ?? null,
    f1: consent.data?.f1 ?? null,
  }
  const setForm = setEdits

  const save = useMutation({
    mutationFn: putTruthConsent,
    onSuccess: (saved) => {
      setEdits(null)
      queryClient.setQueryData(['truth-consent'], saved)
      queryClient.invalidateQueries({ queryKey: ['truth-my-contribution'] })
      toast.show(
        saved.opted_in
          ? `Sharing on — ${saved.outcomes_contributed} outcomes contributed`
          : 'Sharing off — your contributed outcomes were deleted',
      )
    },
    onError: (error) => toast.show(describeApiError(error), 'error'),
  })

  const dirty =
    consent.data !== undefined &&
    (form.opted_in !== consent.data.opted_in ||
      form.share_school_type !== consent.data.share_school_type ||
      form.share_f1 !== consent.data.share_f1 ||
      form.school_type !== consent.data.school_type ||
      form.f1 !== consent.data.f1)

  return (
    <Section
      title="Truth Engine sharing"
      description="Pool your application outcomes anonymously so students can see what really happens at each company."
    >
      <div className="space-y-4 text-sm text-muted">
        <p>
          When sharing is on, your application results (company, how far you got, timing) become
          anonymous statistics. No name, email, or anything that identifies you is ever shown,
          and a company's numbers stay hidden until at least 5 people have contributed. Turning
          sharing off deletes your contributed outcomes immediately.
        </p>
        {consent.data?.opted_in && (
          <p>
            Currently contributing{' '}
            <span className="font-medium text-ink">{consent.data.outcomes_contributed}</span>{' '}
            outcomes.
          </p>
        )}
        {consent.isError && (
          <p role="alert" className="text-danger">
            {describeApiError(consent.error)}
          </p>
        )}
      </div>

      <div className="mt-5 space-y-4">
        <div className="flex items-center justify-between gap-4">
          <div>
            <p className="text-sm font-medium text-ink">Share my outcomes anonymously</p>
            <p className="text-xs text-muted">Opt in or out any time — opting out deletes them.</p>
          </div>
          <Switch
            checked={form.opted_in}
            onChange={(opted_in) => setForm({ ...form, opted_in })}
            label="Share my outcomes anonymously"
            disabled={consent.isLoading || save.isPending}
          />
        </div>

        <div className="flex items-center justify-between gap-4">
          <div>
            <p className="text-sm font-medium text-ink">Include my school type</p>
            <p className="text-xs text-muted">
              A coarse label only (e.g. HBCU) — never your school's name.
            </p>
          </div>
          <Switch
            checked={form.share_school_type}
            onChange={(share_school_type) =>
              setForm({ ...form, share_school_type, school_type: share_school_type ? form.school_type : null })
            }
            label="Include my school type"
            disabled={consent.isLoading || save.isPending}
          />
        </div>
        {form.share_school_type && (
          <div className="field">
            <label className="label" htmlFor="truth-school-type">
              School type
            </label>
            <select
              id="truth-school-type"
              value={form.school_type ?? ''}
              onChange={(e) => setForm({ ...form, school_type: e.target.value || null })}
              className="input sm:max-w-xs"
            >
              <option value="">Choose…</option>
              <option value="hbcu">HBCU</option>
              <option value="hsi">HSI</option>
              <option value="community_college">Community college</option>
              <option value="other">Other</option>
            </select>
          </div>
        )}

        <div className="flex items-center justify-between gap-4">
          <div>
            <p className="text-sm font-medium text-ink">Include my F-1 status</p>
            <p className="text-xs text-muted">
              Powers the F-1 interview rate — also hidden until 5+ F-1 students contribute.
            </p>
          </div>
          <Switch
            checked={form.share_f1}
            onChange={(share_f1) => setForm({ ...form, share_f1, f1: share_f1 ? form.f1 : null })}
            label="Include my F-1 status"
            disabled={consent.isLoading || save.isPending}
          />
        </div>
        {form.share_f1 && (
          <div className="field">
            <label className="label" htmlFor="truth-f1">
              Are you on an F-1 visa?
            </label>
            <select
              id="truth-f1"
              value={form.f1 === null ? '' : String(form.f1)}
              onChange={(e) =>
                setForm({ ...form, f1: e.target.value === '' ? null : e.target.value === 'true' })
              }
              className="input sm:max-w-xs"
            >
              <option value="">Choose…</option>
              <option value="true">Yes, F-1</option>
              <option value="false">No</option>
            </select>
          </div>
        )}

        <button
          type="button"
          onClick={() => save.mutate(form)}
          disabled={!dirty || save.isPending || consent.isLoading}
          className="btn btn-primary"
        >
          {save.isPending ? 'Saving…' : 'Save sharing choices'}
        </button>
        {!form.opted_in && consent.data?.opted_in && (
          <p className="text-xs text-warning">
            Saving with sharing off deletes your contributed outcomes right away.
          </p>
        )}
      </div>
    </Section>
  )
}

const TIMEZONES = [
  'America/New_York',
  'America/Chicago',
  'America/Denver',
  'America/Los_Angeles',
  'America/Anchorage',
  'Pacific/Honolulu',
  'UTC',
  'Europe/London',
  'Africa/Harare',
  'Asia/Kolkata',
]

function ToggleRow({
  title,
  description,
  checked,
  onChange,
  disabled,
}: {
  title: string
  description: string
  checked: boolean
  onChange: (checked: boolean) => void
  disabled?: boolean
}) {
  return (
    <div className="flex items-center justify-between gap-4">
      <div>
        <p className="text-sm font-medium text-ink">{title}</p>
        <p className="text-xs text-muted">{description}</p>
      </div>
      <Switch checked={checked} onChange={onChange} label={title} disabled={disabled} />
    </div>
  )
}

function NotificationsSection() {
  const { user, setUser } = useAuth()
  const queryClient = useQueryClient()
  const toast = useToast()
  const prefs = useQuery({
    queryKey: ['notification-preferences'],
    queryFn: getNotificationPreferences,
    retry: false,
  })
  // Local edits overlay the saved preferences; null means "showing saved".
  const [edits, setEdits] = useState<NotificationPreferencesInput | null>(null)
  const saved: NotificationPreferencesInput | null = prefs.data ? toInput(prefs.data) : null
  const form: NotificationPreferencesInput = edits ??
    saved ?? {
      email_enabled: true,
      whatsapp_enabled: false,
      in_app_enabled: true,
      category_deadlines: true,
      category_new_matches: true,
      category_visa_news: true,
      category_weekly_summary: true,
      category_referral_requests: true,
      quiet_hours_enabled: false,
      quiet_hours_start: null,
      quiet_hours_end: null,
      timezone: 'America/Chicago',
      phone_number: null,
    }
  const setForm = (next: NotificationPreferencesInput) => setEdits(next)
  const patch = (changes: Partial<NotificationPreferencesInput>) =>
    setForm({ ...form, ...changes })

  const phone = form.phone_number ?? ''
  const phoneProblem = edits ? phoneError(phone, form.whatsapp_enabled) : null
  const quietProblem = edits
    ? quietHoursError(form.quiet_hours_enabled, form.quiet_hours_start, form.quiet_hours_end)
    : null
  const normalizedPhone = normalizePhoneNumber(phone)
  const normalizedForm: NotificationPreferencesInput = {
    ...form,
    phone_number: normalizedPhone ? normalizedPhone : null,
  }
  const dirty = saved !== null && edits !== null && !inputsEqual(normalizedForm, saved)
  const sendingLive = prefs.data?.whatsapp_sending_live ?? false
  const busy = prefs.isLoading || !saved

  const save = useMutation({
    mutationFn: putNotificationPreferences,
    onSuccess: (next) => {
      setEdits(null)
      queryClient.setQueryData(['notification-preferences'], next)
      // Email + new matches is the existing daily digest; keep the account
      // copy in sync with what the server just stored.
      if (user) {
        setUser({
          ...user,
          digest_enabled: next.email_enabled && next.category_new_matches,
        })
      }
      toast.show(
        next.whatsapp_enabled && !next.whatsapp_sending_live
          ? 'Preferences saved — WhatsApp stays pending until sending launches'
          : 'Notification preferences saved',
      )
    },
    onError: (error) => toast.show(describeApiError(error), 'error'),
  })

  const timezoneOptions = TIMEZONES.includes(form.timezone)
    ? TIMEZONES
    : [form.timezone, ...TIMEZONES]

  return (
    <Section
      title="Notifications"
      description="Choose what OfferFlow tells you about, and where. Email and in-app preferences apply now; WhatsApp is coming soon."
    >
      {!sendingLive && (
        <div className="mb-5 rounded-lg border border-brand-200 bg-brand-50 p-4 text-sm text-brand-900">
          <p className="font-medium">WhatsApp sending is not live yet.</p>
          <p className="mt-1 text-brand-800">
            Save your preferences and we'll notify you when it launches. No WhatsApp messages
            will be sent until then, and your number is never shown publicly.
          </p>
        </div>
      )}
      {prefs.isError && (
        <p role="alert" className="mb-4 text-sm text-danger">
          {describeApiError(prefs.error)}
        </p>
      )}

      <p className="label mb-3">Channels</p>
      <div className="space-y-4">
        <ToggleRow
          title="Email"
          description={
            user?.is_demo
              ? 'Not sent for demo accounts'
              : `Sent to ${user?.email ?? 'your account email'} — with New matches on, this is your daily job digest`
          }
          checked={form.email_enabled}
          onChange={(email_enabled) => patch({ email_enabled })}
          disabled={busy || save.isPending}
        />
        <ToggleRow
          title="WhatsApp (coming soon)"
          description="Deadline nudges and alerts in WhatsApp, once sending launches. Saving this only records your opt-in."
          checked={form.whatsapp_enabled}
          onChange={(whatsapp_enabled) => patch({ whatsapp_enabled })}
          disabled={busy || save.isPending}
        />
        <ToggleRow
          title="In-app"
          description="Alerts inside OfferFlow as in-app notifications roll out."
          checked={form.in_app_enabled}
          onChange={(in_app_enabled) => patch({ in_app_enabled })}
          disabled={busy || save.isPending}
        />
      </div>

      <div className="field mt-5">
        <label className="label" htmlFor="notification-phone">
          WhatsApp phone number
        </label>
        <input
          id="notification-phone"
          type="tel"
          autoComplete="tel"
          inputMode="tel"
          value={phone}
          onChange={(e) => patch({ phone_number: e.target.value || null })}
          placeholder="+1 312 555 0142"
          aria-invalid={phoneProblem !== null}
          className="input sm:max-w-xs"
          disabled={busy || save.isPending}
        />
        {phoneProblem ? (
          <p role="alert" className="hint mt-2 text-danger">
            {phoneProblem}
          </p>
        ) : (
          <p className="hint mt-2">
            Include your country code. Private — only you can see it, and it is never shared
            with other students or employers.
          </p>
        )}
        {prefs.data && (
          <p className="mt-2 text-xs text-muted">
            Status: {whatsappStatusLabel(prefs.data.whatsapp_opt_in_status, sendingLive)}
          </p>
        )}
      </div>

      <p className="label mb-3 mt-6">Tell me about</p>
      <div className="space-y-4">
        <ToggleRow
          title="Deadlines"
          description="Application, assessment and interview deadlines coming up."
          checked={form.category_deadlines}
          onChange={(category_deadlines) => patch({ category_deadlines })}
          disabled={busy || save.isPending}
        />
        <ToggleRow
          title="New matches & live openings"
          description="Fresh roles that fit you, including F-1-open postings. Drives the daily email digest."
          checked={form.category_new_matches}
          onChange={(category_new_matches) => patch({ category_new_matches })}
          disabled={busy || save.isPending}
        />
        <ToggleRow
          title="Visa news"
          description="Policy changes that could affect F-1, CPT and OPT students."
          checked={form.category_visa_news}
          onChange={(category_visa_news) => patch({ category_visa_news })}
          disabled={busy || save.isPending}
        />
        <ToggleRow
          title="Weekly summary"
          description="A once-a-week recap of your pipeline and next actions."
          checked={form.category_weekly_summary}
          onChange={(category_weekly_summary) => patch({ category_weekly_summary })}
          disabled={busy || save.isPending}
        />
        <ToggleRow
          title="Referral requests"
          description="When another student asks you for a referral, or answers yours."
          checked={form.category_referral_requests}
          onChange={(category_referral_requests) => patch({ category_referral_requests })}
          disabled={busy || save.isPending}
        />
      </div>

      <p className="label mb-3 mt-6">Quiet hours</p>
      <ToggleRow
        title="Pause notifications overnight"
        description="Non-urgent notifications wait until quiet hours end. Applies once WhatsApp and in-app alerts send."
        checked={form.quiet_hours_enabled}
        onChange={(quiet_hours_enabled) =>
          patch({
            quiet_hours_enabled,
            quiet_hours_start: form.quiet_hours_start ?? '22:00',
            quiet_hours_end: form.quiet_hours_end ?? '07:00',
          })
        }
        disabled={busy || save.isPending}
      />
      {form.quiet_hours_enabled && (
        <div className="mt-4 grid gap-4 sm:grid-cols-3">
          <div className="field">
            <label className="label" htmlFor="quiet-start">
              From
            </label>
            <input
              id="quiet-start"
              type="time"
              value={form.quiet_hours_start ?? ''}
              onChange={(e) => patch({ quiet_hours_start: e.target.value || null })}
              className="input"
              disabled={busy || save.isPending}
            />
          </div>
          <div className="field">
            <label className="label" htmlFor="quiet-end">
              Until
            </label>
            <input
              id="quiet-end"
              type="time"
              value={form.quiet_hours_end ?? ''}
              onChange={(e) => patch({ quiet_hours_end: e.target.value || null })}
              className="input"
              disabled={busy || save.isPending}
            />
          </div>
          <div className="field">
            <label className="label" htmlFor="quiet-timezone">
              Timezone
            </label>
            <select
              id="quiet-timezone"
              value={form.timezone}
              onChange={(e) => patch({ timezone: e.target.value })}
              className="input"
              disabled={busy || save.isPending}
            >
              {timezoneOptions.map((tz) => (
                <option key={tz} value={tz}>
                  {tz.replaceAll('_', ' ')}
                </option>
              ))}
            </select>
          </div>
        </div>
      )}
      {quietProblem && (
        <p role="alert" className="hint mt-2 text-danger">
          {quietProblem}
        </p>
      )}

      <button
        type="button"
        onClick={() => save.mutate(normalizedForm)}
        disabled={!dirty || phoneProblem !== null || quietProblem !== null || save.isPending || busy}
        className="btn btn-primary mt-6"
      >
        {save.isPending ? 'Saving…' : 'Save notification preferences'}
      </button>
    </Section>
  )
}

export function SettingsPage() {
  const { user, setUser } = useAuth()
  const queryClient = useQueryClient()
  const toast = useToast()
  const [tokenName, setTokenName] = useState('Chrome')
  const [created, setCreated] = useState<CreatedApiToken | null>(null)

  const tokens = useQuery({ queryKey: ['tokens'], queryFn: getTokens })

  const create = useMutation({
    mutationFn: createToken,
    onSuccess: (token) => {
      setCreated(token)
      queryClient.invalidateQueries({ queryKey: ['tokens'] })
    },
    onError: () => toast.show("Couldn't create a token", 'error'),
  })

  const revoke = useMutation({
    mutationFn: revokeToken,
    onSuccess: () => {
      toast.show('Token revoked')
      queryClient.invalidateQueries({ queryKey: ['tokens'] })
    },
  })

  const preferences = useMutation({
    mutationFn: updatePreferences,
    onSuccess: (updated) => {
      setUser(updated)
      queryClient.invalidateQueries({ queryKey: ['recommendations'] })
    },
  })

  function handleCreate(event: FormEvent) {
    event.preventDefault()
    create.mutate(tokenName.trim() || 'Browser extension')
  }

  return (
    <div className="min-h-screen bg-canvas">
      <AppHeader active="settings" />

      <main className="page max-w-4xl">
        <PageHeader title="Settings" description="Your account, browser extension and job alerts." />

        <div className="space-y-4">
          <Section title="Account" description="The details you signed up with.">
            <dl className="grid gap-4 text-sm sm:grid-cols-2">
              {[
                ['Name', user?.full_name],
                ['Email', user?.is_demo ? 'Demo account' : user?.email],
                ['University', user?.university ?? 'Not set'],
                ['Graduation year', user?.grad_year ?? 'Not set'],
              ].map(([label, value]) => (
                <div key={label as string}>
                  <dt className="text-xs text-muted">{label}</dt>
                  <dd className="mt-0.5 font-medium text-ink">{value}</dd>
                </div>
              ))}
            </dl>
          </Section>

          <Section
            title="Browser extension"
            description="Saves applications automatically the moment you hit submit, on almost any job site."
          >
            <ol className="mb-5 space-y-2 text-sm text-ink-soft">
              {[
                <>
                  Install the OfferFlow extension.{' '}
                  <a href={EXTENSION_GUIDE} target="_blank" rel="noreferrer" className="link">
                    Installation guide ↗
                  </a>
                </>,
                'Create an access token below.',
                'Paste it into the extension when it opens its settings.',
              ].map((step, i) => (
                <li key={i} className="flex gap-3">
                  <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-subtle text-[11px] font-semibold text-ink-soft ring-1 ring-line">
                    {i + 1}
                  </span>
                  <span>{step}</span>
                </li>
              ))}
            </ol>

            <AnimatePresence>
              {created && <NewTokenNotice token={created} onDone={() => setCreated(null)} />}
            </AnimatePresence>

            <form onSubmit={handleCreate} className="flex flex-col gap-2 sm:flex-row">
              <input
                value={tokenName}
                onChange={(e) => setTokenName(e.target.value)}
                maxLength={60}
                aria-label="Token name"
                placeholder="Token name, e.g. Chrome on laptop"
                className="input sm:max-w-xs"
              />
              <button type="submit" disabled={create.isPending} className="btn btn-primary">
                {create.isPending ? 'Creating…' : 'Create access token'}
              </button>
            </form>

            {tokens.data && tokens.data.length > 0 && (
              <ul className="mt-5 divide-y divide-line rounded-lg border border-line">
                <AnimatePresence initial={false}>
                  {tokens.data.map((token) => (
                    <motion.li
                      key={token.id}
                      layout
                      initial={{ opacity: 0 }}
                      animate={{ opacity: 1 }}
                      exit={{ opacity: 0 }}
                      className="flex items-center justify-between gap-3 px-4 py-3 text-sm"
                    >
                      <div className="min-w-0">
                        <p className="truncate font-medium text-ink">{token.name}</p>
                        <p className="text-xs text-muted">
                          <code className="font-mono">{token.prefix}…</code> · created {timeAgo(token.created_at)}
                          {' · '}
                          {token.last_used_at ? `last used ${timeAgo(token.last_used_at)}` : 'never used'}
                        </p>
                      </div>
                      <button
                        onClick={() => {
                          if (confirm(`Revoke "${token.name}"? The extension using it will stop syncing.`)) {
                            revoke.mutate(token.id)
                          }
                        }}
                        className="link-danger text-xs font-medium"
                      >
                        Revoke
                      </button>
                    </motion.li>
                  ))}
                </AnimatePresence>
              </ul>
            )}
          </Section>

          <Section
            title="Job alerts"
            description="What new openings should match. Turn the daily email digest on or off under Notifications below (Email + New matches)."
          >
            <div>
              <p className="label mb-2">Interests</p>
              <div className="rounded-lg border border-line-strong px-2 py-1.5 focus-within:border-brand-600 focus-within:ring-4 focus-within:ring-brand-600/10">
                <KeywordEditor
                  keywords={user?.job_keywords ?? []}
                  onChange={(job_keywords) => preferences.mutate({ job_keywords })}
                  disabled={preferences.isPending}
                />
              </div>
              <p className="hint mt-2">Roles, skills or industries. Recommendations also learn from your resume.</p>
            </div>
          </Section>

          <NotificationsSection />

          <TruthSharingSection />
        </div>
      </main>
    </div>
  )
}
