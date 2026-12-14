import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { getApplications } from '../api/applications'
import { describeApiError } from '../api/client'
import {
  getLiveOpenings,
  getNews,
  getOpportunities,
  newsCategoryLabel,
  SPONSORSHIP_CHIP,
  sponsorshipTitle,
  trackLabel,
  TRACKS,
  NEWS_CATEGORIES,
  type LiveOpening,
  type NewsCategory,
  type NewsItem,
  type Opportunity,
  type OpportunityKind,
  type Track,
} from '../api/intelligence'
import { AppHeader } from '../components/AppHeader'
import { EmptyState } from '../components/EmptyState'
import { PageHeader } from '../components/PageHeader'
import { Skeleton } from '../components/Skeleton'
import { Switch } from '../components/Switch'
import { dueSoon } from '../lib/deadlines'
import { timeAgo } from '../lib/time'

type Tab = 'visa' | 'jobs' | 'opportunities' | 'deadlines'

const TABS: { value: Tab; label: string }[] = [
  { value: 'visa', label: 'Visa News' },
  { value: 'jobs', label: 'New Jobs' },
  { value: 'opportunities', label: 'Opportunities' },
  { value: 'deadlines', label: 'Deadlines' },
]

function formatDate(iso: string): string {
  const date = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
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

function CardSkeletons() {
  return (
    <div className="space-y-3" aria-label="Loading">
      {Array.from({ length: 3 }, (_, i) => (
        <div key={i} className="card space-y-3 p-5">
          <Skeleton className="h-4 w-2/3" />
          <Skeleton className="h-3 w-full" />
          <Skeleton className="h-3 w-1/3" />
        </div>
      ))}
    </div>
  )
}

function FilterChip({
  label,
  selected,
  onClick,
}: {
  label: string
  selected: boolean
  onClick: () => void
}) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onClick}
      className={`shrink-0 rounded-full px-3 py-1.5 text-xs font-medium ring-1 ring-inset transition-colors ${
        selected
          ? 'bg-brand-600 text-white ring-brand-600'
          : 'bg-surface text-muted ring-line hover:text-ink'
      }`}
    >
      {label}
    </button>
  )
}

// --- Visa news ---------------------------------------------------------------

function NewsCard({ item }: { item: NewsItem }) {
  return (
    <article className="card card-interactive p-5">
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="chip chip-brand">{newsCategoryLabel(item.category)}</span>
        <span className="text-xs text-muted">
          {formatDate(item.published_at)} · {timeAgo(item.published_at)}
        </span>
        {item.effective_date && (
          <span className="chip chip-warning">Effective {formatDate(item.effective_date)}</span>
        )}
      </div>
      <h3 className="mt-2.5 text-sm font-semibold text-ink">
        <a href={item.url} target="_blank" rel="noreferrer" className="hover:underline">
          {item.title}
        </a>
      </h3>
      {item.summary && <p className="mt-1.5 text-sm text-muted">{item.summary}</p>}
      {item.who_affected.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          <span className="text-xs font-medium text-ink-soft">Who's affected:</span>
          {item.who_affected.map((who) => (
            <span key={who} className="chip chip-neutral">
              {who}
            </span>
          ))}
        </div>
      )}
      <p className="mt-3 text-xs text-muted">
        Source:{' '}
        <a href={item.url} target="_blank" rel="noreferrer" className="link">
          {item.source} ↗
        </a>
      </p>
    </article>
  )
}

function VisaNewsTab() {
  const [category, setCategory] = useState<NewsCategory | undefined>(undefined)
  const news = useQuery({
    queryKey: ['intelligence-news', category ?? 'all'],
    queryFn: () => getNews(category),
  })

  return (
    <div>
      <div className="mb-4 flex gap-1.5 overflow-x-auto pb-1" aria-label="Filter by category">
        <FilterChip
          label="All"
          selected={category === undefined}
          onClick={() => setCategory(undefined)}
        />
        {NEWS_CATEGORIES.map((c) => (
          <FilterChip
            key={c.value}
            label={c.label}
            selected={category === c.value}
            onClick={() => setCategory(c.value)}
          />
        ))}
      </div>

      {news.isLoading && <CardSkeletons />}
      {news.isError && <ErrorNote error={news.error} />}
      {news.data && news.data.items.length === 0 && (
        <EmptyState
          title="No visa news yet"
          description="Nothing in this category so far. New Federal Register documents will appear here as they're picked up."
        />
      )}
      {news.data && news.data.items.length > 0 && (
        <div className="space-y-3">
          {news.data.items.map((item) => (
            <NewsCard key={item.id} item={item} />
          ))}
        </div>
      )}
      <p className="mt-5 rounded-lg border border-line bg-subtle px-4 py-3 text-xs text-muted">
        {news.data?.disclaimer ??
          'Summaries are copied from the source document and are not legal advice. Always read the linked source and check with your school’s international office before acting.'}
      </p>
    </div>
  )
}

// --- New jobs ----------------------------------------------------------------

export function LiveOpeningCard({ opening }: { opening: LiveOpening }) {
  const seen = opening.posted_at ?? opening.first_seen_at
  return (
    <article className="card card-interactive p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="text-sm font-semibold text-ink">
            <a href={opening.url} target="_blank" rel="noreferrer" className="hover:underline">
              {opening.title}
            </a>
          </h3>
          <p className="mt-0.5 text-sm text-muted">
            {opening.company}
            {opening.location ? ` · ${opening.location}` : ''}
          </p>
        </div>
        <span className="shrink-0 text-xs text-muted" title={formatDate(seen)}>
          {timeAgo(seen)}
        </span>
      </div>
      <div className="mt-3 flex flex-wrap gap-1.5">
        <span
          className={SPONSORSHIP_CHIP[opening.sponsorship.status]}
          title={sponsorshipTitle(opening.sponsorship)}
        >
          {opening.sponsorship.label}
        </span>
        {opening.f1_open ? (
          <span className="chip chip-brand">F-1 open</span>
        ) : (
          <span className="chip chip-danger">Excludes F-1 / sponsorship</span>
        )}
        {trackLabel(opening.track) && (
          <span className="chip chip-neutral">{trackLabel(opening.track)}</span>
        )}
        <span className="chip chip-neutral">{opening.job_type}</span>
        {opening.tags.slice(0, 3).map((tag) => (
          <span key={tag} className="chip chip-neutral">
            {tag}
          </span>
        ))}
      </div>
      <p className="mt-3 text-xs text-muted">
        via {opening.source} ·{' '}
        <a href={opening.url} target="_blank" rel="noreferrer" className="link">
          View posting ↗
        </a>
      </p>
    </article>
  )
}

function NewJobsTab() {
  const live = useQuery({
    queryKey: ['intelligence-live', 'recent'],
    queryFn: () => getLiveOpenings({ limit: 20 }),
  })

  return (
    <div>
      <p className="mb-4 text-sm text-muted">
        The freshest openings from monitored sources.{' '}
        <Link to="/live" className="link">
          Open Live Openings
        </Link>{' '}
        for filters and minute-by-minute refresh.
      </p>
      {live.isLoading && <CardSkeletons />}
      {live.isError && <ErrorNote error={live.error} />}
      {live.data && live.data.items.length === 0 && (
        <EmptyState
          title="No new openings right now"
          description={`Nothing new in the last ${live.data.window_days} days from monitored sources. Check back soon — sources are checked about every minute.`}
        />
      )}
      {live.data && live.data.items.length > 0 && (
        <div className="space-y-3">
          {live.data.items.map((opening) => (
            <LiveOpeningCard key={opening.id} opening={opening} />
          ))}
        </div>
      )}
    </div>
  )
}

// --- Opportunities -----------------------------------------------------------

const KIND_LABELS: Record<OpportunityKind, string> = {
  scholarship: 'Scholarship',
  fellowship: 'Fellowship',
  hackathon: 'Hackathon',
}

function f1Chip(opportunity: Opportunity) {
  const f1 = opportunity.eligibility.f1
  if (f1 === 'open') return <span className="chip chip-brand">F-1 open</span>
  if (f1 === 'restricted') return <span className="chip chip-danger">F-1 restricted</span>
  if (f1 === 'verify') return <span className="chip chip-warning">Verify F-1 eligibility</span>
  return null
}

function OpportunityCard({ opportunity }: { opportunity: Opportunity }) {
  const eligibility = opportunity.eligibility
  const tracks = (eligibility.tracks ?? []).filter((t) => t !== 'all')
  return (
    <article className="card card-interactive p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="text-sm font-semibold text-ink">
            <a href={opportunity.url} target="_blank" rel="noreferrer" className="hover:underline">
              {opportunity.name}
            </a>
          </h3>
          <p className="mt-0.5 text-sm text-muted">{opportunity.org}</p>
        </div>
        {opportunity.amount && (
          <span className="shrink-0 text-sm font-medium text-ink">{opportunity.amount}</span>
        )}
      </div>
      {opportunity.description && (
        <p className="mt-2 text-sm text-muted">{opportunity.description}</p>
      )}
      <div className="mt-3 flex flex-wrap gap-1.5">
        <span className="chip chip-neutral">{KIND_LABELS[opportunity.kind]}</span>
        {f1Chip(opportunity)}
        {eligibility.hbcu && <span className="chip chip-brand">HBCU</span>}
        {tracks.map((track) => (
          <span key={track} className="chip chip-neutral">
            {trackLabel(track) ?? track}
          </span>
        ))}
        {(eligibility.tags ?? []).map((tag) => (
          <span key={tag} className="chip chip-neutral">
            {tag}
          </span>
        ))}
      </div>
      <p className="mt-3 text-xs text-muted">
        {opportunity.deadline
          ? `Deadline: ${formatDate(opportunity.deadline)}`
          : (opportunity.deadline_note ?? 'Deadline varies — verify on the program site.')}
        {' · '}
        <a href={opportunity.url} target="_blank" rel="noreferrer" className="link">
          Program site ↗
        </a>
      </p>
    </article>
  )
}

function OpportunitiesTab() {
  const [kind, setKind] = useState<OpportunityKind | undefined>(undefined)
  const [f1Only, setF1Only] = useState(false)
  const [hbcuOnly, setHbcuOnly] = useState(false)
  const [track, setTrack] = useState<Track | undefined>(undefined)

  const opportunities = useQuery({
    queryKey: ['intelligence-opportunities', kind ?? 'all', f1Only, hbcuOnly, track ?? 'all'],
    queryFn: () =>
      getOpportunities({
        kind,
        f1: f1Only ? true : undefined,
        hbcu: hbcuOnly ? true : undefined,
        track,
      }),
  })

  return (
    <div>
      <div className="mb-4 space-y-3">
        <div className="flex gap-1.5 overflow-x-auto pb-1" aria-label="Filter by kind">
          <FilterChip label="All kinds" selected={kind === undefined} onClick={() => setKind(undefined)} />
          {(Object.keys(KIND_LABELS) as OpportunityKind[]).map((value) => (
            <FilterChip
              key={value}
              label={`${KIND_LABELS[value]}s`}
              selected={kind === value}
              onClick={() => setKind(value)}
            />
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
          <span className="flex items-center gap-2 text-sm text-ink-soft">
            <Switch checked={f1Only} onChange={setF1Only} label="F-1 friendly only" />
            F-1 friendly
          </span>
          <span className="flex items-center gap-2 text-sm text-ink-soft">
            <Switch checked={hbcuOnly} onChange={setHbcuOnly} label="HBCU programs only" />
            HBCU
          </span>
          <label className="flex items-center gap-2 text-sm text-ink-soft">
            Track
            <select
              value={track ?? ''}
              onChange={(e) => setTrack((e.target.value || undefined) as Track | undefined)}
              className="input input-sm w-auto"
            >
              <option value="">All tracks</option>
              {TRACKS.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      {opportunities.isLoading && <CardSkeletons />}
      {opportunities.isError && <ErrorNote error={opportunities.error} />}
      {opportunities.data && opportunities.data.items.length === 0 && (
        <EmptyState
          title="No opportunities match those filters"
          description="Try clearing a filter — the catalog covers scholarships, fellowships, and hackathons."
        />
      )}
      {opportunities.data && opportunities.data.items.length > 0 && (
        <div className="space-y-3">
          {opportunities.data.items.map((opportunity) => (
            <OpportunityCard key={opportunity.id} opportunity={opportunity} />
          ))}
        </div>
      )}
      <p className="mt-5 rounded-lg border border-line bg-subtle px-4 py-3 text-xs text-muted">
        {opportunities.data?.disclaimer ??
          'Deadlines and eligibility change every cycle — verify both on the program’s own site before applying.'}
      </p>
    </div>
  )
}

// --- Deadlines ---------------------------------------------------------------

function DeadlinesTab() {
  const applications = useQuery({ queryKey: ['applications'], queryFn: getApplications })
  const due = applications.data ? dueSoon(applications.data, new Date(), 60) : []

  return (
    <div>
      <p className="mb-4 text-sm text-muted">
        Deadlines from your own applications, soonest first (next 60 days, overdue included).
        Manage them on your{' '}
        <Link to="/dashboard" className="link">
          dashboard
        </Link>
        .
      </p>
      {applications.isLoading && <CardSkeletons />}
      {applications.isError && <ErrorNote error={applications.error} />}
      {applications.data && due.length === 0 && (
        <EmptyState
          title="No deadlines coming up"
          description="None of your applications has a deadline in the next 60 days. Add deadlines on the dashboard and they'll show up here."
          action={
            <Link to="/dashboard" className="btn btn-primary">
              Go to dashboard
            </Link>
          }
        />
      )}
      {due.length > 0 && (
        <section aria-label="Your upcoming deadlines" className="card p-5">
          <ul className="divide-y divide-line">
            {due.map(({ application, daysUntil, label }) => (
              <li
                key={application.id}
                className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm first:pt-0 last:pb-0"
              >
                <span className="min-w-0">
                  <span className="font-medium text-ink">{application.company}</span>
                  <span className="text-muted">
                    {' '}
                    · {application.role} · {application.status}
                    {application.deadline ? ` · ${formatDate(application.deadline)}` : ''}
                  </span>
                </span>
                <span className={daysUntil <= 1 ? 'chip chip-danger' : 'chip chip-warning'}>
                  {label}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}

// --- Page --------------------------------------------------------------------

export function IntelligencePage() {
  const [tab, setTab] = useState<Tab>('visa')

  return (
    <div className="min-h-screen bg-canvas">
      <AppHeader active="intelligence" />
      <main className="page max-w-4xl">
        <PageHeader
          title="Intelligence"
          description="Visa and policy changes, fresh openings, scholarships and fellowships, and your deadlines — in one place."
        />

        <div
          role="tablist"
          aria-label="Intelligence sections"
          className="mb-6 flex gap-1 overflow-x-auto border-b border-line"
        >
          {TABS.map((t) => (
            <button
              key={t.value}
              role="tab"
              aria-selected={tab === t.value}
              onClick={() => setTab(t.value)}
              className={`shrink-0 border-b-2 px-3 py-2 text-sm font-medium transition-colors ${
                tab === t.value
                  ? 'border-brand-600 text-ink'
                  : 'border-transparent text-muted hover:text-ink'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        {tab === 'visa' && <VisaNewsTab />}
        {tab === 'jobs' && <NewJobsTab />}
        {tab === 'opportunities' && <OpportunitiesTab />}
        {tab === 'deadlines' && <DeadlinesTab />}
      </main>
    </div>
  )
}
