import { useRef, useState, type FormEvent } from 'react'
import {
  approvalsBreakdownLine,
  approvalsLine,
  fetchStayScore,
  type StayScoreResult,
} from '../api/stayScore'
import { ApiError } from '../api/client'

type SearchState =
  | { kind: 'idle' }
  | { kind: 'loading'; company: string }
  | { kind: 'error'; message: string }
  | { kind: 'result'; result: StayScoreResult }

function scoreTone(score: number | null): { text: string; bar: string; chip: string } {
  if (score === null) {
    return { text: 'text-muted', bar: 'bg-line-strong', chip: 'chip chip-neutral' }
  }
  if (score >= 70) return { text: 'text-brand-700', bar: 'bg-brand-600', chip: 'chip chip-brand' }
  if (score >= 40) return { text: 'text-warning', bar: 'bg-warning', chip: 'chip chip-warning' }
  return { text: 'text-danger', bar: 'bg-danger', chip: 'chip chip-danger' }
}

function ResultCard({ result }: { result: StayScoreResult }) {
  const tone = scoreTone(result.stayScore)
  const displayName = result.matchedCompany ?? result.company
  const { postings } = result
  const countsLine = approvalsLine(result)
  const breakdownLine = approvalsBreakdownLine(result)

  return (
    <article className="rounded-2xl border border-line bg-surface p-5 text-left shadow-overlay sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="eyebrow">Stay Score</p>
          <h3 className="mt-1 text-xl font-semibold tracking-tight break-words text-ink">
            {displayName}
          </h3>
          {result.matchedCompany && result.matchedCompany !== result.company && (
            <p className="mt-0.5 text-xs text-muted">Matched from “{result.company}”</p>
          )}
          <span className={`${tone.chip} mt-2.5`}>{result.label}</span>
        </div>

        <div className="text-right" aria-label={result.stayScore === null ? 'Stay Score unknown' : `Stay Score ${result.stayScore} out of 100`}>
          {result.stayScore === null ? (
            <>
              <p className={`text-4xl font-semibold tracking-tight ${tone.text}`}>Unknown</p>
              <p className="mt-1 max-w-44 text-xs leading-relaxed text-muted">
                No score — we don’t guess. That is not evidence they never sponsor.
              </p>
            </>
          ) : (
            <>
              <p className={`text-5xl font-semibold tracking-tight tabular-nums ${tone.text}`}>
                {result.stayScore}
                <span className="text-lg font-medium text-muted">/100</span>
              </p>
              <div
                className="mt-2 h-1.5 w-32 overflow-hidden rounded-full bg-subtle"
                role="img"
                aria-hidden="true"
              >
                <div className={`h-full rounded-full ${tone.bar}`} style={{ width: `${result.stayScore}%` }} />
              </div>
            </>
          )}
        </div>
      </div>

      {countsLine && (
        <p className="mt-4 text-sm font-medium text-ink">
          {countsLine}
          {breakdownLine && (
            <span className="block text-xs font-normal text-muted">
              {breakdownLine}
            </span>
          )}
        </p>
      )}

      {/* The counts/seed line above already carries the evidence; only fall
          back to the raw evidence sentence when there is no such line. */}
      {!countsLine && result.evidence ? (
        <p className="mt-4 text-sm leading-relaxed text-ink-soft">{result.evidence}</p>
      ) : !countsLine ? (
        <p className="mt-2 text-sm leading-relaxed text-ink-soft">
          {displayName} is not in our H-1B employer dataset yet, so there is no sponsorship
          history to score. Check the posting’s own work-authorization wording.
        </p>
      ) : null}

      <div className="mt-5 border-t border-line pt-4">
        <h4 className="text-xs font-semibold tracking-wide text-ink uppercase">
          Active postings on OfferFlow
        </h4>
        {postings.active === 0 ? (
          <p className="mt-2 text-sm text-muted">
            No active postings for this company here yet, so the score rests on sponsorship
            history alone.
          </p>
        ) : (
          <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {[
              { label: 'Classified', value: postings.active },
              { label: 'Sponsorship-friendly', value: postings.friendly },
              { label: 'Excludes sponsorship', value: postings.excluded },
              { label: 'Unstated', value: postings.unstated },
            ].map((stat) => (
              <div key={stat.label} className="rounded-lg bg-subtle px-3 py-2.5">
                <dd className="text-lg font-semibold text-ink tabular-nums">{stat.value}</dd>
                <dt className="mt-0.5 text-[11px] leading-tight text-muted">{stat.label}</dt>
              </div>
            ))}
          </dl>
        )}
      </div>

      {(result.methodology || result.howItWorks || result.cptOptNote) && (
        <details className="group mt-4 rounded-lg border border-line bg-canvas px-4 py-3">
          <summary className="cursor-pointer text-sm font-medium text-ink select-none">
            How this score is calculated
          </summary>
          <div className="mt-3 space-y-2.5 text-sm leading-relaxed text-muted">
            {result.methodology && <p>{result.methodology}</p>}
            {result.howItWorks && <p>{result.howItWorks}</p>}
            {result.cptOptNote && <p>{result.cptOptNote}</p>}
          </div>
        </details>
      )}

      <p className="mt-4 text-xs leading-relaxed text-muted">{result.disclaimer}</p>
    </article>
  )
}

/**
 * The hero hook: a public, no-signup Stay Score lookup. Anyone can type a
 * company and get an honest sponsorship answer (or an honest "unknown")
 * before creating an account.
 */
export function StayScoreSearch() {
  const [company, setCompany] = useState('')
  const [state, setState] = useState<SearchState>({ kind: 'idle' })
  // Guards against a slow earlier request overwriting a newer result.
  const requestRef = useRef(0)

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    const queried = company.trim()
    if (!queried) {
      setState({ kind: 'error', message: 'Type a company name first.' })
      return
    }
    const requestId = ++requestRef.current
    setState({ kind: 'loading', company: queried })
    try {
      const result = await fetchStayScore(queried)
      if (requestRef.current === requestId) setState({ kind: 'result', result })
    } catch (err) {
      if (requestRef.current !== requestId) return
      setState({
        kind: 'error',
        message:
          err instanceof ApiError
            ? err.message
            : "Couldn't check that company. It may be a cold start — try again in a moment.",
      })
    }
  }

  const isLoading = state.kind === 'loading'

  return (
    <div className="w-full max-w-2xl">
      <form onSubmit={handleSubmit} className="text-left">
        <label htmlFor="stay-score-company" className="block text-center text-base font-semibold text-ink sm:text-lg">
          Type a company — will they keep you in America?
        </label>
        <div className="mt-3 flex flex-col gap-2.5 sm:flex-row">
          <input
            id="stay-score-company"
            name="company"
            type="text"
            autoComplete="organization"
            maxLength={200}
            value={company}
            onChange={(event) => setCompany(event.target.value)}
            placeholder="Microsoft, Google, that startup…"
            aria-describedby="stay-score-hint"
            className="min-w-0 flex-1 rounded-xl border border-line-strong bg-surface px-4 py-3.5 text-base text-ink shadow-card transition outline-none placeholder:text-faint focus:border-brand-600 focus:ring-4 focus:ring-brand-600/10"
          />
          <button type="submit" disabled={isLoading} className="btn btn-primary btn-lg shrink-0 px-6 py-3.5 text-base">
            {isLoading ? (
              <>
                <span
                  className="h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent"
                  aria-hidden="true"
                />
                Checking…
              </>
            ) : (
              'Check Stay Score'
            )}
          </button>
        </div>
        <p id="stay-score-hint" className="mt-2.5 text-center text-xs text-muted">
          Free, no sign-up. Scored from H-1B sponsorship history and live posting wording.
        </p>
      </form>

      <div aria-live="polite" aria-busy={isLoading} className="mt-5">
        {state.kind === 'loading' && (
          <div className="rounded-2xl border border-line bg-surface p-5 text-left shadow-card" role="status">
            <p className="flex items-center gap-2.5 text-sm font-medium text-ink">
              <span
                className="h-4 w-4 shrink-0 animate-spin rounded-full border-2 border-brand-600 border-t-transparent"
                aria-hidden="true"
              />
              Checking {state.company}…
            </p>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              If this takes a while, the server is waking up from a cold start — that can take
              up to a minute. Hang tight.
            </p>
          </div>
        )}

        {state.kind === 'error' && (
          <p role="alert" className="rounded-xl border border-danger/20 bg-danger-soft px-4 py-3 text-left text-sm text-danger">
            {state.message}
          </p>
        )}

        {state.kind === 'result' && <ResultCard result={state.result} />}
      </div>
    </div>
  )
}
