import type { ReactNode } from 'react'
import type { OutcomeWin } from '../api/outcomes'

const OUTCOME_TYPE_LABELS: Record<OutcomeWin['outcome_type'], string> = {
  offer: 'Offer',
  internship: 'Internship',
}

/** One win on the wall. Shared by /outcomes and the landing teaser so
 * both render exactly what the public API returned — nothing added. */
export function OutcomeWinCard({
  win,
  action,
}: {
  win: OutcomeWin
  action?: ReactNode
}) {
  return (
    <article className="card flex h-full flex-col p-5 text-left">
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="chip chip-brand">{OUTCOME_TYPE_LABELS[win.outcome_type]}</span>
        <span className="chip chip-neutral">{win.season}</span>
      </div>
      <h3 className="mt-3 font-semibold text-ink">{win.company}</h3>
      <p className="mt-0.5 text-sm text-muted">{win.role}</p>
      {win.note && <p className="mt-3 text-sm leading-relaxed text-ink-soft">“{win.note}”</p>}
      <div className="mt-auto flex items-end justify-between gap-3 pt-4">
        <p className="text-sm text-muted">
          <span className="font-medium text-ink-soft">
            {win.is_anonymous || !win.display_name ? 'Anonymous student' : win.display_name}
          </span>
          <span className="block text-xs">{win.school}</span>
        </p>
        {action}
      </div>
    </article>
  )
}
