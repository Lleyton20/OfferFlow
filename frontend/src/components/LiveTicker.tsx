import { useEffect, useState } from 'react'
import { API_URL } from '../api/client'
import { timeAgo } from '../lib/time'

/**
 * Live openings ticker for the landing page. Tries
 * `GET /intelligence/live?limit=10` and renders whatever real items come
 * back — company, title, sponsorship badge, time ago. If the endpoint is
 * not public yet, errors, or returns nothing, it shows an honest empty
 * line instead of fake openings.
 */

interface LiveItem {
  company: string
  title: string
  badge: string | null
  firstSeenAt: string | null
  url: string | null
}

type TickerState =
  | { kind: 'loading' }
  | { kind: 'ready'; items: LiveItem[] }
  | { kind: 'empty' }

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === 'object' && value !== null ? (value as Record<string, unknown>) : {}
}

function asString(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value.trim() : null
}

/** Tolerant parse of `{ items: [{ company, title, first_seen_at, sponsorship: { label } }] }`. */
function parseLiveItems(body: unknown): LiveItem[] {
  const rawItems = Array.isArray(body) ? body : asRecord(body).items
  if (!Array.isArray(rawItems)) return []

  const items: LiveItem[] = []
  for (const raw of rawItems) {
    const item = asRecord(raw)
    const company = asString(item.company)
    const title = asString(item.title)
    if (!company || !title) continue
    const sponsorship = asRecord(item.sponsorship)
    const url = asString(item.url)
    items.push({
      company,
      title,
      badge:
        asString(sponsorship.label) ??
        asString(item.sponsorship_label) ??
        asString(item.badge),
      firstSeenAt: asString(item.first_seen_at) ?? asString(item.firstSeenAt),
      url: url && /^https?:\/\//i.test(url) ? url : null,
    })
    if (items.length >= 10) break
  }
  return items
}

function badgeClass(badge: string): string {
  const label = badge.toLowerCase()
  if (/(friendly|open|sponsor|h-?1b history|yes)/.test(label) && !/(no|not|exclud)/.test(label)) {
    return 'chip chip-brand'
  }
  if (/(exclud|no sponsorship|not eligible|citizen)/.test(label)) return 'chip chip-danger'
  return 'chip chip-neutral'
}

function seenLabel(iso: string | null): string | null {
  if (!iso) return null
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return null
  return timeAgo(iso)
}

export function LiveTicker() {
  const [state, setState] = useState<TickerState>({ kind: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    let timedOut = false
    const timer = setTimeout(() => {
      timedOut = true
      controller.abort()
    }, 20_000)
    const base = API_URL.replace(/\/+$/, '')

    fetch(`${base}/intelligence/live?limit=10`, {
      // Credentials included so signed-in visitors still see the feed while
      // the endpoint requires auth; signed-out visitors just get the empty
      // state below. No session handling is triggered either way.
      credentials: 'include',
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    })
      .then(async (response) => {
        if (!response.ok) throw new Error(`status ${response.status}`)
        return response.json() as Promise<unknown>
      })
      .then((body) => {
        const items = parseLiveItems(body)
        setState(items.length > 0 ? { kind: 'ready', items } : { kind: 'empty' })
      })
      .catch(() => {
        // A timeout still shows the empty state; only unmount stays silent.
        if (timedOut || !controller.signal.aborted) setState({ kind: 'empty' })
      })
      .finally(() => clearTimeout(timer))

    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [])

  return (
    <section aria-labelledby="live-openings-heading" className="w-full max-w-5xl text-left">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="live-openings-heading" className="flex items-center gap-2 text-base font-semibold text-ink">
          <span className="relative flex h-2 w-2" aria-hidden="true">
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-brand-500 opacity-60" />
            <span className="relative inline-flex h-2 w-2 rounded-full bg-brand-600" />
          </span>
          Live openings
        </h2>
        <p className="text-xs text-muted">Fresh postings as sources are checked, with sponsorship badges.</p>
      </div>

      <div aria-live="polite" className="mt-3 overflow-hidden rounded-2xl border border-line bg-surface shadow-card">
        {state.kind === 'loading' && (
          <p className="px-5 py-4 text-sm text-muted" role="status">
            Checking live openings…
          </p>
        )}

        {state.kind === 'empty' && (
          <p className="px-5 py-4 text-sm text-muted">
            Live openings appear here as sources are checked
          </p>
        )}

        {state.kind === 'ready' && (
          <ul className="divide-y divide-line">
            {state.items.map((item, index) => {
              const seen = seenLabel(item.firstSeenAt)
              return (
                <li
                  key={`${item.company}-${item.title}-${index}`}
                  className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-5 py-3"
                >
                  <span className="text-sm font-semibold text-ink">{item.company}</span>
                  {item.url ? (
                    <a
                      href={item.url}
                      target="_blank"
                      rel="noreferrer"
                      className="min-w-0 flex-1 truncate text-sm text-ink-soft underline-offset-4 hover:text-brand-700 hover:underline"
                    >
                      {item.title}
                    </a>
                  ) : (
                    <span className="min-w-0 flex-1 truncate text-sm text-ink-soft">{item.title}</span>
                  )}
                  {item.badge && <span className={badgeClass(item.badge)}>{item.badge}</span>}
                  {seen && (
                    <time dateTime={item.firstSeenAt ?? undefined} className="text-xs whitespace-nowrap text-muted">
                      {seen}
                    </time>
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </section>
  )
}
