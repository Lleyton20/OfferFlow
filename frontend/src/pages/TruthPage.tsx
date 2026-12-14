import { useQuery } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { describeApiError } from '../api/client'
import {
  getCompanyStats,
  getMyContribution,
  searchTruthCompanies,
  type CompanyStats,
} from '../api/truth'
import { AppHeader } from '../components/AppHeader'
import { EmptyState } from '../components/EmptyState'
import { PageHeader } from '../components/PageHeader'
import { Skeleton } from '../components/Skeleton'
import { Switch } from '../components/Switch'

function pct(rate: number | null): string {
  return rate === null ? '—' : `${Math.round(rate * 100)}%`
}

function SampleBadge() {
  return (
    <span className="chip chip-warning" title="Includes seeded sample data for demonstration">
      SAMPLE
    </span>
  )
}

function ContributionCard() {
  const contribution = useQuery({
    queryKey: ['truth-my-contribution'],
    queryFn: getMyContribution,
    retry: false,
  })

  return (
    <section aria-label="Your contribution" className="card mb-6 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-ink">Your contribution</h2>
          {contribution.data ? (
            contribution.data.opted_in ? (
              <p className="mt-1 text-sm text-muted">
                You're sharing anonymized outcomes —{' '}
                <span className="font-medium text-ink">
                  {contribution.data.outcomes_contributed}
                </span>{' '}
                contributed so far.
                {contribution.data.unlocked
                  ? ' Company statistics are unlocked for you.'
                  : ' Add more application outcomes to unlock full company statistics.'}
              </p>
            ) : (
              <p className="mt-1 text-sm text-muted">
                You're not sharing outcomes yet. Opting in is anonymous and revocable — it turns
                your application results into pooled statistics nobody can trace back to you.
              </p>
            )
          ) : (
            <p className="mt-1 text-sm text-muted">
              Share your outcomes anonymously to unlock what really happens at each company.
            </p>
          )}
        </div>
        <Link to="/settings" className="btn btn-secondary btn-sm shrink-0">
          {contribution.data?.opted_in ? 'Manage sharing' : 'Opt in to share'}
        </Link>
      </div>
    </section>
  )
}

function CompanySearch({ includeSample }: { includeSample: boolean }) {
  const [draft, setDraft] = useState('')
  const [query, setQuery] = useState('')
  const navigate = useNavigate()

  const search = useQuery({
    queryKey: ['truth-search', query, includeSample],
    queryFn: () => searchTruthCompanies(query, includeSample),
  })

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setQuery(draft.trim())
  }

  const sampleSuffix = includeSample ? '?sample=1' : ''

  return (
    <section aria-label="Search companies" className="mb-6">
      <form onSubmit={handleSubmit} className="flex flex-col gap-2 sm:flex-row">
        <label className="sr-only" htmlFor="truth-company-search">
          Company name
        </label>
        <input
          id="truth-company-search"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          maxLength={200}
          placeholder="Search a company, e.g. Google"
          className="input flex-1"
        />
        <button type="submit" className="btn btn-primary">
          Search
        </button>
      </form>

      <div className="mt-4">
        {search.isLoading && (
          <div className="card space-y-3 p-5" aria-label="Loading companies">
            <Skeleton className="h-4 w-1/2" />
            <Skeleton className="h-3 w-1/3" />
          </div>
        )}
        {search.isError && (
          <div
            role="alert"
            className="rounded-lg border border-danger/20 bg-danger-soft px-4 py-3 text-sm text-danger"
          >
            {describeApiError(search.error)}
          </div>
        )}
        {search.data && search.data.results.length === 0 && (
          <EmptyState
            title={query ? `No outcome data for “${query}” yet` : 'No companies with outcome data yet'}
            description="Statistics appear once at least 5 people have shared outcomes for a company — below that, numbers stay hidden to protect everyone who contributed."
          />
        )}
        {search.data && search.data.results.length > 0 && (
          <ul className="card divide-y divide-line">
            {search.data.results.map((result) => (
              <li key={result.company_normalized}>
                <button
                  type="button"
                  onClick={() =>
                    navigate(`/truth/${encodeURIComponent(result.company)}${sampleSuffix}`)
                  }
                  className="flex w-full flex-wrap items-center justify-between gap-2 px-5 py-3.5 text-left text-sm transition-colors hover:bg-subtle"
                >
                  <span className="flex min-w-0 items-center gap-2">
                    <span className="truncate font-medium text-ink">{result.company}</span>
                    {result.sample && <SampleBadge />}
                  </span>
                  {result.suppressed ? (
                    <span className="chip chip-neutral">
                      Not enough data yet ({result.contributors_range ?? '<5'} contributors)
                    </span>
                  ) : (
                    <span className="text-xs text-muted">
                      {result.contributors} contributors · {result.applications} applications
                    </span>
                  )}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}

const FUNNEL_STAGES: { key: keyof NonNullable<CompanyStats['funnel']>; label: string }[] = [
  { key: 'applied', label: 'Applied' },
  { key: 'online_assessment', label: 'Online assessment' },
  { key: 'recruiter_screen', label: 'Recruiter screen' },
  { key: 'technical_interview', label: 'Technical interview' },
  { key: 'final_round', label: 'Final round' },
  { key: 'offer', label: 'Offer' },
]

function CompanyDetail({ company, includeSample }: { company: string; includeSample: boolean }) {
  const stats = useQuery({
    queryKey: ['truth-company', company, includeSample],
    queryFn: () => getCompanyStats(company, includeSample),
  })

  if (stats.isLoading) {
    return (
      <div className="card space-y-3 p-5" aria-label="Loading company statistics">
        <Skeleton className="h-5 w-1/3" />
        <Skeleton className="h-3 w-2/3" />
        <Skeleton className="h-3 w-1/2" />
      </div>
    )
  }
  if (stats.isError) {
    return (
      <div
        role="alert"
        className="rounded-lg border border-danger/20 bg-danger-soft px-4 py-3 text-sm text-danger"
      >
        {describeApiError(stats.error)}
      </div>
    )
  }
  if (!stats.data) return null
  const data = stats.data

  return (
    <section aria-label={`Outcome statistics for ${data.company}`} className="card p-5">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-base font-semibold text-ink">{data.company}</h2>
        {data.sample && <SampleBadge />}
        {data.confidence && <span className="chip chip-brand">Confidence: {data.confidence}</span>}
        {(data.season || data.track) && (
          <span className="chip chip-neutral">
            {[data.season, data.track].filter(Boolean).join(' · ')}
          </span>
        )}
      </div>

      {data.suppressed ? (
        <div className="mt-4">
          <p className="text-sm text-muted">
            Not enough shared outcomes to show statistics for {data.company} yet — fewer than 5
            people have contributed ({data.contributors_range ?? '<5'}). Numbers stay hidden
            below 5 contributors so nobody's results can be identified. As more people opt in,
            this page fills in.
          </p>
          <p className="mt-3 text-sm text-muted">
            Applied here yourself?{' '}
            <Link to="/settings" className="link">
              Opt in to share your outcome anonymously
            </Link>{' '}
            and help unlock it.
          </p>
        </div>
      ) : (
        <>
          <p className="mt-1 text-sm text-muted">
            Based on {data.applications} applications from {data.contributors} contributors.
            {data.sample &&
              ' These numbers include seeded SAMPLE data for demonstration — not real student outcomes.'}
          </p>

          <dl className="mt-5 grid grid-cols-2 gap-4 sm:grid-cols-4">
            {[
              ['Response rate', pct(data.response_rate)],
              ['Reached OA', pct(data.oa_rate)],
              ['Reached interview', pct(data.interview_rate)],
              ['Offer rate', pct(data.offer_rate)],
            ].map(([label, value]) => (
              <div key={label}>
                <dt className="text-xs text-muted">{label}</dt>
                <dd className="mt-0.5 text-xl font-semibold text-ink">{value}</dd>
              </div>
            ))}
          </dl>

          <div className="mt-4 flex flex-wrap gap-x-6 gap-y-1 text-sm text-muted">
            {data.median_days_to_response !== null && (
              <span>
                Median time to first response:{' '}
                <span className="font-medium text-ink">
                  {Math.round(data.median_days_to_response)} days
                </span>
              </span>
            )}
            <span>
              F-1 interview rate:{' '}
              {data.f1_suppressed ? (
                <span className="font-medium text-ink">
                  hidden — fewer than 5 F-1 contributors so far
                </span>
              ) : (
                <span className="font-medium text-ink">{pct(data.f1_interview_rate)}</span>
              )}
            </span>
          </div>

          {data.funnel && (
            <div className="mt-6">
              <h3 className="text-sm font-semibold text-ink">How far applications got</h3>
              <ul className="mt-3 space-y-2.5">
                {FUNNEL_STAGES.map(({ key, label }) => {
                  const value = data.funnel?.[key] ?? 0
                  const base = data.funnel?.applied ?? 0
                  const width = base > 0 ? Math.round((value / base) * 100) : 0
                  return (
                    <li key={key} className="flex items-center gap-3 text-sm">
                      <span className="w-36 shrink-0 truncate text-ink-soft">{label}</span>
                      <span
                        className="h-2 flex-1 overflow-hidden rounded-full bg-subtle"
                        role="progressbar"
                        aria-valuemin={0}
                        aria-valuemax={100}
                        aria-valuenow={width}
                        aria-label={`${label}: ${value} of ${base} applications`}
                      >
                        <span
                          className="block h-full rounded-full bg-brand-600"
                          style={{ width: `${width}%` }}
                        />
                      </span>
                      <span className="w-16 shrink-0 text-right text-xs tabular-nums text-muted">
                        {value} · {width}%
                      </span>
                    </li>
                  )
                })}
              </ul>
              <p className="mt-3 text-xs text-muted">
                {data.funnel.rejected} of {data.funnel.applied} applications ended in rejection.
                Self-reported by students who opted in — treat as a signal, not a guarantee.
              </p>
            </div>
          )}
        </>
      )}
    </section>
  )
}

export function TruthPage() {
  const { company } = useParams<{ company?: string }>()
  const [searchParams, setSearchParams] = useSearchParams()
  const includeSample = searchParams.get('sample') === '1'

  function setIncludeSample(value: boolean) {
    setSearchParams(value ? { sample: '1' } : {}, { replace: true })
  }

  return (
    <div className="min-h-screen bg-canvas">
      <AppHeader active="truth" />
      <main className="page max-w-4xl">
        <PageHeader
          title="Truth Engine"
          description="What really happens after you apply — pooled, anonymized outcomes from students who opted in. No names, no emails, and nothing shown for a company until at least 5 people have contributed."
          actions={
            <span className="flex items-center gap-2 text-sm text-ink-soft">
              <Switch
                checked={includeSample}
                onChange={setIncludeSample}
                label="Include SAMPLE demo data"
              />
              Include <SampleBadge /> data
            </span>
          }
        />

        {includeSample && (
          <p className="mb-6 rounded-lg border border-warning/30 bg-warning-soft px-4 py-3 text-sm text-warning">
            SAMPLE data is on: seeded demo numbers are mixed into everything below so you can see
            how the page works. Turn it off for real contributed outcomes only.
          </p>
        )}

        <ContributionCard />

        {company ? (
          <>
            <p className="mb-4">
              <Link to={`/truth${includeSample ? '?sample=1' : ''}`} className="link text-sm">
                ← All companies
              </Link>
            </p>
            <CompanyDetail company={company} includeSample={includeSample} />
          </>
        ) : (
          <CompanySearch includeSample={includeSample} />
        )}
      </main>
    </div>
  )
}
