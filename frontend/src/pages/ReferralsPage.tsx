import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { describeApiError } from '../api/client'
import {
  createCptReport,
  createPledge,
  createReferralRequest,
  deletePledge,
  getPledges,
  getReferralRequests,
  respondToRequest,
  searchCptCompanies,
  type CptCompany,
  type Pledge,
  type ReferralRequest,
  type RequestStatus,
} from '../api/referrals'
import { AppHeader } from '../components/AppHeader'
import { EmptyState } from '../components/EmptyState'
import { PageHeader } from '../components/PageHeader'
import { Skeleton } from '../components/Skeleton'
import { Switch } from '../components/Switch'
import { useToast } from '../components/useToast'
import { timeAgo } from '../lib/time'

function pct(rate: number | null): string {
  return rate === null ? '—' : `${Math.round(rate * 100)}%`
}

function ErrorNote({ error }: { error: unknown }) {
  return (
    <div
      role="alert"
      className="rounded-lg border border-danger/20 bg-danger-soft px-4 py-3 text-sm text-danger"
    >
      {describeApiError(error)}
    </div>
  )
}

const STATUS_CHIP: Record<RequestStatus, string> = {
  pending: 'chip chip-warning',
  accepted: 'chip chip-brand',
  declined: 'chip chip-danger',
  completed: 'chip chip-neutral',
}

// --- Pledge board ------------------------------------------------------------

function RequestForm({ pledge, onDone }: { pledge: Pledge; onDone: () => void }) {
  const toast = useToast()
  const queryClient = useQueryClient()
  const [message, setMessage] = useState('')
  const [resumeUrl, setResumeUrl] = useState('')

  const request = useMutation({
    mutationFn: () =>
      createReferralRequest(pledge.id, {
        message: message.trim(),
        resume_url: resumeUrl.trim() || null,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['referral-requests'] })
      queryClient.invalidateQueries({ queryKey: ['referral-pledges'] })
      toast.show(`Request sent to ${pledge.pledger_name}`)
      onDone()
    },
    onError: (error) => toast.show(describeApiError(error), 'error'),
  })

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (!message.trim()) {
      toast.show('Write a short message first', 'error')
      return
    }
    if (resumeUrl.trim() && !/^https?:\/\//i.test(resumeUrl.trim())) {
      toast.show('Resume link must start with http:// or https://', 'error')
      return
    }
    request.mutate()
  }

  return (
    <form onSubmit={handleSubmit} className="mt-4 space-y-3 border-t border-line pt-4">
      <div className="field">
        <label className="label" htmlFor={`request-message-${pledge.id}`}>
          Message to {pledge.pledger_name}
        </label>
        <textarea
          id={`request-message-${pledge.id}`}
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          rows={3}
          maxLength={2000}
          placeholder="Who you are, the role you're targeting, and why you're a fit. They only see your display name and this message."
          className="input resize-y"
        />
      </div>
      <div className="field">
        <label className="label" htmlFor={`request-resume-${pledge.id}`}>
          Resume link <span className="font-normal text-muted">(optional)</span>
        </label>
        <input
          id={`request-resume-${pledge.id}`}
          value={resumeUrl}
          onChange={(e) => setResumeUrl(e.target.value)}
          maxLength={500}
          placeholder="https://…"
          className="input"
        />
      </div>
      <div className="flex flex-wrap gap-2">
        <button type="submit" disabled={request.isPending} className="btn btn-primary btn-sm">
          {request.isPending ? 'Sending…' : 'Send request'}
        </button>
        <button type="button" onClick={onDone} className="btn btn-secondary btn-sm">
          Cancel
        </button>
      </div>
      <p className="text-xs text-muted">
        A pending request doesn't use up a slot — only an accepted one does.
      </p>
    </form>
  )
}

function PledgeCard({ pledge }: { pledge: Pledge }) {
  const toast = useToast()
  const queryClient = useQueryClient()
  const [requesting, setRequesting] = useState(false)

  const remove = useMutation({
    mutationFn: () => deletePledge(pledge.id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['referral-pledges'] })
      toast.show('Pledge removed')
    },
    onError: (error) => toast.show(describeApiError(error), 'error'),
  })

  const full = pledge.slots_remaining <= 0

  return (
    <article className="card p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="text-sm font-semibold text-ink">{pledge.company}</h3>
          <p className="mt-0.5 text-sm text-muted">
            {pledge.role_area} · pledged by {pledge.is_mine ? 'you' : pledge.pledger_name} ·{' '}
            {timeAgo(pledge.created_at)}
          </p>
        </div>
        <span className={full ? 'chip chip-neutral' : 'chip chip-brand'}>
          {full
            ? 'All slots taken'
            : `${pledge.slots_remaining} of ${pledge.slots_total} slot${pledge.slots_total === 1 ? '' : 's'} left`}
        </span>
      </div>
      {pledge.notes && <p className="mt-2 text-sm text-muted">{pledge.notes}</p>}
      <div className="mt-3 flex flex-wrap gap-2">
        {!pledge.is_mine && !full && !requesting && (
          <button
            type="button"
            onClick={() => setRequesting(true)}
            className="btn btn-primary btn-sm"
          >
            Request referral
          </button>
        )}
        {pledge.is_mine && (
          <button
            type="button"
            onClick={() => {
              if (confirm(`Remove your ${pledge.company} pledge? Request history is kept.`)) {
                remove.mutate()
              }
            }}
            disabled={remove.isPending}
            className="btn btn-ghost btn-sm text-danger hover:text-danger"
          >
            Remove my pledge
          </button>
        )}
      </div>
      {requesting && <RequestForm pledge={pledge} onDone={() => setRequesting(false)} />}
    </article>
  )
}

function PledgeBoard() {
  const [draft, setDraft] = useState('')
  const [company, setCompany] = useState('')
  const [includeFull, setIncludeFull] = useState(false)

  const pledges = useQuery({
    queryKey: ['referral-pledges', company, includeFull],
    queryFn: () => getPledges(company || undefined, includeFull),
  })

  return (
    <section aria-label="Referral pledge board">
      <h2 className="text-base font-semibold text-ink">Pledge board</h2>
      <p className="mt-1 text-sm text-muted">
        Employees and alums pledge referral slots; you request one. People see display names
        only — never emails.
      </p>

      <form
        onSubmit={(e) => {
          e.preventDefault()
          setCompany(draft.trim())
        }}
        className="mt-4 flex flex-col gap-2 sm:flex-row"
      >
        <label className="sr-only" htmlFor="pledge-company-filter">
          Filter by company
        </label>
        <input
          id="pledge-company-filter"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          maxLength={200}
          placeholder="Filter by company"
          className="input flex-1"
        />
        <button type="submit" className="btn btn-secondary">
          Filter
        </button>
        {company && (
          <button
            type="button"
            onClick={() => {
              setDraft('')
              setCompany('')
            }}
            className="btn btn-ghost"
          >
            Clear
          </button>
        )}
      </form>
      <span className="mt-3 flex items-center gap-2 text-sm text-ink-soft">
        <Switch checked={includeFull} onChange={setIncludeFull} label="Show full pledges" />
        Show pledges with no slots left
      </span>

      <div className="mt-4">
        {pledges.isLoading && (
          <div className="card space-y-3 p-5" aria-label="Loading pledges">
            <Skeleton className="h-4 w-1/2" />
            <Skeleton className="h-3 w-1/3" />
          </div>
        )}
        {pledges.isError && <ErrorNote error={pledges.error} />}
        {pledges.data && pledges.data.results.length === 0 && (
          <EmptyState
            title={company ? `No pledges at ${company} yet` : 'No referral pledges yet'}
            description="When someone pledges referral slots at a company, they'll show up here. Got a role somewhere? Pledge slots below and pay it forward."
          />
        )}
        {pledges.data && pledges.data.results.length > 0 && (
          <div className="space-y-3">
            {pledges.data.results.map((pledge) => (
              <PledgeCard key={pledge.id} pledge={pledge} />
            ))}
          </div>
        )}
      </div>
    </section>
  )
}

function PledgeForm() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const [company, setCompany] = useState('')
  const [roleArea, setRoleArea] = useState('')
  const [slots, setSlots] = useState(1)
  const [notes, setNotes] = useState('')

  const create = useMutation({
    mutationFn: () =>
      createPledge({
        company: company.trim(),
        role_area: roleArea.trim(),
        slots_total: slots,
        notes: notes.trim() || null,
      }),
    onSuccess: (pledge) => {
      queryClient.invalidateQueries({ queryKey: ['referral-pledges'] })
      toast.show(`Pledged ${pledge.slots_total} slot${pledge.slots_total === 1 ? '' : 's'} at ${pledge.company}`)
      setCompany('')
      setRoleArea('')
      setSlots(1)
      setNotes('')
    },
    onError: (error) => toast.show(describeApiError(error), 'error'),
  })

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (!company.trim() || !roleArea.trim()) {
      toast.show('Company and role area are required', 'error')
      return
    }
    create.mutate()
  }

  return (
    <section aria-label="Pledge referral slots" className="card mt-6 p-5">
      <h2 className="text-sm font-semibold text-ink">Pledge referral slots</h2>
      <p className="mt-1 text-sm text-muted">
        Work or intern somewhere students want in? Offer a few referrals. Your display name is
        shown; your email never is.
      </p>
      <form onSubmit={handleSubmit} className="mt-4 grid gap-4 sm:grid-cols-2">
        <div className="field">
          <label className="label" htmlFor="pledge-company">
            Company
          </label>
          <input
            id="pledge-company"
            value={company}
            onChange={(e) => setCompany(e.target.value)}
            maxLength={200}
            placeholder="e.g. Microsoft"
            className="input"
          />
        </div>
        <div className="field">
          <label className="label" htmlFor="pledge-role-area">
            Role area
          </label>
          <input
            id="pledge-role-area"
            value={roleArea}
            onChange={(e) => setRoleArea(e.target.value)}
            maxLength={100}
            placeholder="e.g. SWE intern"
            className="input"
          />
        </div>
        <div className="field">
          <label className="label" htmlFor="pledge-slots">
            Slots you're offering
          </label>
          <input
            id="pledge-slots"
            type="number"
            min={1}
            max={50}
            value={slots}
            onChange={(e) => setSlots(Math.min(50, Math.max(1, Number(e.target.value) || 1)))}
            className="input sm:max-w-32"
          />
        </div>
        <div className="field">
          <label className="label" htmlFor="pledge-notes">
            Notes <span className="font-normal text-muted">(optional)</span>
          </label>
          <input
            id="pledge-notes"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            maxLength={1000}
            placeholder="e.g. Happy to refer F-1 students"
            className="input"
          />
        </div>
        <div className="sm:col-span-2">
          <button type="submit" disabled={create.isPending} className="btn btn-primary">
            {create.isPending ? 'Pledging…' : 'Pledge slots'}
          </button>
        </div>
      </form>
    </section>
  )
}

// --- My requests -------------------------------------------------------------

function RequestRow({
  request,
  direction,
}: {
  request: ReferralRequest
  direction: 'sent' | 'received'
}) {
  const toast = useToast()
  const queryClient = useQueryClient()

  const respond = useMutation({
    mutationFn: (status: 'accepted' | 'declined' | 'completed') =>
      respondToRequest(request.id, status),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ['referral-requests'] })
      queryClient.invalidateQueries({ queryKey: ['referral-pledges'] })
      toast.show(`Request ${updated.status}`)
    },
    onError: (error) => toast.show(describeApiError(error), 'error'),
  })

  return (
    <li className="px-5 py-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="min-w-0 text-sm">
          <span className="font-medium text-ink">{request.company}</span>
          <span className="text-muted">
            {' '}
            · {request.role_area} · {direction === 'sent' ? 'to' : 'from'}{' '}
            {request.counterpart_name} · {timeAgo(request.created_at)}
          </span>
        </p>
        <span className={STATUS_CHIP[request.status]}>{request.status}</span>
      </div>
      <p className="mt-2 whitespace-pre-wrap text-sm text-muted">{request.message}</p>
      {request.resume_url && (
        <p className="mt-1.5 text-sm">
          <a href={request.resume_url} target="_blank" rel="noreferrer" className="link">
            Resume ↗
          </a>
        </p>
      )}
      {direction === 'received' && request.status === 'pending' && (
        <div className="mt-3 flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => respond.mutate('accepted')}
            disabled={respond.isPending}
            className="btn btn-primary btn-sm"
          >
            Accept (uses a slot)
          </button>
          <button
            type="button"
            onClick={() => respond.mutate('declined')}
            disabled={respond.isPending}
            className="btn btn-secondary btn-sm"
          >
            Decline
          </button>
        </div>
      )}
      {direction === 'received' && request.status === 'accepted' && (
        <div className="mt-3">
          <button
            type="button"
            onClick={() => respond.mutate('completed')}
            disabled={respond.isPending}
            className="btn btn-secondary btn-sm"
          >
            Mark referral submitted
          </button>
        </div>
      )}
    </li>
  )
}

function MyRequests() {
  const requests = useQuery({ queryKey: ['referral-requests'], queryFn: getReferralRequests })

  return (
    <section aria-label="My referral requests" className="mt-10">
      <h2 className="text-base font-semibold text-ink">My requests</h2>
      {requests.isLoading && (
        <div className="card mt-4 space-y-3 p-5" aria-label="Loading your requests">
          <Skeleton className="h-4 w-1/2" />
          <Skeleton className="h-3 w-1/3" />
        </div>
      )}
      {requests.isError && (
        <div className="mt-4">
          <ErrorNote error={requests.error} />
        </div>
      )}
      {requests.data && (
        <div className="mt-4 space-y-6">
          <div>
            <h3 className="text-sm font-semibold text-ink">Sent</h3>
            {requests.data.sent.length === 0 ? (
              <p className="mt-1.5 text-sm text-muted">
                You haven't requested a referral yet — find a pledge above.
              </p>
            ) : (
              <ul className="card mt-2 divide-y divide-line">
                {requests.data.sent.map((request) => (
                  <RequestRow key={request.id} request={request} direction="sent" />
                ))}
              </ul>
            )}
          </div>
          <div>
            <h3 className="text-sm font-semibold text-ink">Received on your pledges</h3>
            {requests.data.received.length === 0 ? (
              <p className="mt-1.5 text-sm text-muted">
                No one has requested one of your pledges yet.
              </p>
            ) : (
              <ul className="card mt-2 divide-y divide-line">
                {requests.data.received.map((request) => (
                  <RequestRow key={request.id} request={request} direction="received" />
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </section>
  )
}

// --- CPT employer database ---------------------------------------------------

function CptResult({ company }: { company: CptCompany }) {
  return (
    <li className="px-5 py-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-medium text-ink">{company.company}</span>
        {company.confidence && (
          <span className="chip chip-brand">Confidence: {company.confidence}</span>
        )}
      </div>
      {company.suppressed ? (
        <p className="mt-1.5 text-sm text-muted">
          Not enough reports yet ({company.contributors_range ?? '<5'} contributors) — numbers
          stay hidden below 5 contributors so reporters can't be identified.
        </p>
      ) : (
        <p className="mt-1.5 text-sm text-muted">
          CPT accepted in{' '}
          <span className="font-medium text-ink">{pct(company.cpt_acceptance_rate)}</span> of{' '}
          {company.reports} reports from {company.contributors} students. OPT:{' '}
          {company.opt_suppressed ? (
            <span className="font-medium text-ink">
              hidden — fewer than 5 students answered for OPT
            </span>
          ) : (
            <span className="font-medium text-ink">{pct(company.opt_acceptance_rate)} accepted</span>
          )}
          .
        </p>
      )}
    </li>
  )
}

function CptSearch() {
  const [draft, setDraft] = useState('')
  const [query, setQuery] = useState('')

  const search = useQuery({
    queryKey: ['cpt-search', query],
    queryFn: () => searchCptCompanies(query),
  })

  return (
    <div>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          setQuery(draft.trim())
        }}
        className="flex flex-col gap-2 sm:flex-row"
      >
        <label className="sr-only" htmlFor="cpt-company-search">
          Company name
        </label>
        <input
          id="cpt-company-search"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          maxLength={200}
          placeholder="Search an employer, e.g. Amazon"
          className="input flex-1"
        />
        <button type="submit" className="btn btn-primary">
          Search
        </button>
      </form>

      <div className="mt-4">
        {search.isLoading && (
          <div className="card space-y-3 p-5" aria-label="Loading CPT reports">
            <Skeleton className="h-4 w-1/2" />
            <Skeleton className="h-3 w-1/3" />
          </div>
        )}
        {search.isError && <ErrorNote error={search.error} />}
        {search.data && search.data.results.length === 0 && (
          <EmptyState
            title={query ? `No CPT reports for “${query}” yet` : 'No CPT reports yet'}
            description="Reports are pooled and anonymous. Be the first to report below — numbers only appear once 5 students have reported on a company."
          />
        )}
        {search.data && search.data.results.length > 0 && (
          <ul className="card divide-y divide-line">
            {search.data.results.map((company) => (
              <CptResult key={company.company_normalized} company={company} />
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}

function CptReportForm() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const [company, setCompany] = useState('')
  const [cptAccepted, setCptAccepted] = useState('yes')
  const [optAccepted, setOptAccepted] = useState('unknown')
  const [season, setSeason] = useState('summer-2027')
  const [schoolType, setSchoolType] = useState('')

  const report = useMutation({
    mutationFn: () =>
      createCptReport({
        company: company.trim(),
        cpt_accepted: cptAccepted === 'yes',
        opt_accepted: optAccepted === 'unknown' ? null : optAccepted === 'yes',
        season: season.trim().toLowerCase(),
        school_type: schoolType || null,
      }),
    onSuccess: (saved) => {
      queryClient.invalidateQueries({ queryKey: ['cpt-search'] })
      toast.show(`Thanks — your anonymous report for ${saved.company} is in`)
      setCompany('')
    },
    onError: (error) => toast.show(describeApiError(error), 'error'),
  })

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (!company.trim()) {
      toast.show('Company is required', 'error')
      return
    }
    if (!/^(spring|summer|fall|winter)-20\d{2}$/.test(season.trim().toLowerCase())) {
      toast.show('Season must look like summer-2027', 'error')
      return
    }
    report.mutate()
  }

  return (
    <form onSubmit={handleSubmit} className="card mt-6 p-5">
      <h3 className="text-sm font-semibold text-ink">Report your experience</h3>
      <p className="mt-1 text-sm text-muted">
        Anonymous and pooled — your name is never attached, and nothing shows until 5 students
        have reported on the same company. One report per company per season; reporting again
        updates yours.
      </p>
      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <div className="field">
          <label className="label" htmlFor="cpt-report-company">
            Company
          </label>
          <input
            id="cpt-report-company"
            value={company}
            onChange={(e) => setCompany(e.target.value)}
            maxLength={200}
            placeholder="e.g. Amazon"
            className="input"
          />
        </div>
        <div className="field">
          <label className="label" htmlFor="cpt-report-season">
            Season
          </label>
          <input
            id="cpt-report-season"
            value={season}
            onChange={(e) => setSeason(e.target.value)}
            maxLength={20}
            placeholder="summer-2027"
            className="input"
          />
          <p className="hint">Format: summer-2027</p>
        </div>
        <div className="field">
          <label className="label" htmlFor="cpt-report-cpt">
            Did they accept CPT?
          </label>
          <select
            id="cpt-report-cpt"
            value={cptAccepted}
            onChange={(e) => setCptAccepted(e.target.value)}
            className="input"
          >
            <option value="yes">Yes</option>
            <option value="no">No</option>
          </select>
        </div>
        <div className="field">
          <label className="label" htmlFor="cpt-report-opt">
            Did they accept OPT?
          </label>
          <select
            id="cpt-report-opt"
            value={optAccepted}
            onChange={(e) => setOptAccepted(e.target.value)}
            className="input"
          >
            <option value="unknown">Don't know</option>
            <option value="yes">Yes</option>
            <option value="no">No</option>
          </select>
        </div>
        <div className="field">
          <label className="label" htmlFor="cpt-report-school">
            School type <span className="font-normal text-muted">(optional)</span>
          </label>
          <select
            id="cpt-report-school"
            value={schoolType}
            onChange={(e) => setSchoolType(e.target.value)}
            className="input"
          >
            <option value="">Prefer not to say</option>
            <option value="hbcu">HBCU</option>
            <option value="hsi">HSI</option>
            <option value="community_college">Community college</option>
            <option value="other">Other</option>
          </select>
        </div>
      </div>
      <button type="submit" disabled={report.isPending} className="btn btn-primary mt-4">
        {report.isPending ? 'Saving…' : 'Submit anonymous report'}
      </button>
    </form>
  )
}

// --- Page --------------------------------------------------------------------

export function ReferralsPage() {
  return (
    <div className="min-h-screen bg-canvas">
      <AppHeader active="referrals" />
      <main className="page max-w-4xl">
        <PageHeader
          title="Referrals & CPT"
          description="Referral slots pledged by people already inside, and an anonymous database of which employers actually accept CPT and OPT."
        />

        <PledgeBoard />
        <PledgeForm />
        <MyRequests />

        <section aria-label="CPT employer database" className="mt-12">
          <h2 className="text-base font-semibold text-ink">CPT employer database</h2>
          <p className="mb-4 mt-1 text-sm text-muted">
            Did this employer accept CPT last season? Pooled, anonymous student reports — hidden
            until at least 5 students have reported, so nobody can be identified.
          </p>
          <CptSearch />
          <CptReportForm />
        </section>
      </main>
    </div>
  )
}
