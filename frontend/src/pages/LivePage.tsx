import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { describeApiError } from '../api/client'
import { getLiveOpenings, getLiveStats, TRACKS, type Track } from '../api/intelligence'
import { AppHeader } from '../components/AppHeader'
import { EmptyState } from '../components/EmptyState'
import { PageHeader } from '../components/PageHeader'
import { Skeleton } from '../components/Skeleton'
import { Switch } from '../components/Switch'
import { timeAgo } from '../lib/time'
import { LiveOpeningCard } from './IntelligencePage'

const REFRESH_MS = 60_000

export function LivePage() {
  const [track, setTrack] = useState<Track | undefined>(undefined)
  const [f1OpenOnly, setF1OpenOnly] = useState(false)
  const [paused, setPaused] = useState(false)

  const live = useQuery({
    queryKey: ['intelligence-live', track ?? 'all', f1OpenOnly],
    queryFn: () => getLiveOpenings({ track, f1Open: f1OpenOnly ? true : undefined, limit: 50 }),
    refetchInterval: paused ? false : REFRESH_MS,
  })
  const stats = useQuery({
    queryKey: ['intelligence-stats'],
    queryFn: getLiveStats,
    refetchInterval: paused ? false : REFRESH_MS,
  })

  const lastChecked = stats.data?.last_checked_at ?? null

  return (
    <div className="min-h-screen bg-canvas">
      <AppHeader active="live" />
      <main className="page max-w-4xl">
        <PageHeader
          title="Live Openings"
          description="Fresh postings from monitored company boards, newest first."
          actions={
            <span className="flex items-center gap-2 text-sm text-ink-soft">
              <Switch
                checked={paused}
                onChange={setPaused}
                label="Pause automatic refresh"
              />
              Pause refresh
            </span>
          }
        />

        <section aria-label="Live feed status" className="card mb-6 p-5">
          <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
            <span className="flex items-center gap-2">
              <span
                aria-hidden="true"
                className={`h-2 w-2 rounded-full ${paused ? 'bg-line-strong' : 'bg-brand-500'}`}
              />
              <span className="font-medium text-ink">{paused ? 'Paused' : 'Live'}</span>
            </span>
            {stats.data && (
              <>
                <span className="text-muted">
                  <span className="font-medium text-ink">{stats.data.openings_today}</span>{' '}
                  openings today
                </span>
                <span className="text-muted">
                  <span className="font-medium text-ink">{stats.data.sources_monitored}</span>{' '}
                  sources monitored
                </span>
              </>
            )}
            <span className="text-muted" aria-live="polite">
              {lastChecked
                ? `Sources last checked ${timeAgo(lastChecked)}`
                : 'Sources not checked yet'}
            </span>
          </div>
          <p className="mt-2.5 text-xs text-muted">
            Honest timing: monitored sources are checked about every minute on the server, and
            this page refreshes every 60 seconds{paused ? ' (currently paused)' : ''}. A posting
            can still appear here a little after it goes up on the company's own board — always
            confirm details on the posting itself.
          </p>
        </section>

        <div className="mb-4 flex flex-wrap items-center gap-x-5 gap-y-2">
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
          <span className="flex items-center gap-2 text-sm text-ink-soft">
            <Switch checked={f1OpenOnly} onChange={setF1OpenOnly} label="F-1 open only" />
            F-1 open only
          </span>
          <button
            type="button"
            onClick={() => {
              void live.refetch()
              void stats.refetch()
            }}
            disabled={live.isFetching}
            className="btn btn-secondary btn-sm"
          >
            {live.isFetching ? 'Refreshing…' : 'Refresh now'}
          </button>
          {live.data && (
            <span className="text-xs text-muted" aria-live="polite">
              {live.data.count} opening{live.data.count === 1 ? '' : 's'} in the last{' '}
              {live.data.window_days} days
            </span>
          )}
        </div>

        {live.isLoading && (
          <div className="space-y-3" aria-label="Loading live openings">
            {Array.from({ length: 3 }, (_, i) => (
              <div key={i} className="card space-y-3 p-5">
                <Skeleton className="h-4 w-2/3" />
                <Skeleton className="h-3 w-1/3" />
              </div>
            ))}
          </div>
        )}
        {live.isError && (
          <div
            role="alert"
            className="rounded-lg border border-danger/20 bg-danger-soft px-4 py-3 text-sm text-danger"
          >
            {describeApiError(live.error)}
          </div>
        )}
        {live.data && live.data.items.length === 0 && (
          <EmptyState
            title="No openings match right now"
            description={
              f1OpenOnly || track
                ? 'Try clearing a filter — new postings land throughout the day.'
                : `Nothing new in the last ${live.data.window_days} days from monitored sources. Sources are checked about every minute, so check back soon.`
            }
          />
        )}
        {live.data && live.data.items.length > 0 && (
          <div className="space-y-3">
            {live.data.items.map((opening) => (
              <LiveOpeningCard key={opening.id} opening={opening} />
            ))}
          </div>
        )}
      </main>
    </div>
  )
}
