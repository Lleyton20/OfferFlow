import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { describeApiError } from '../api/client'
import {
  confirmEmailSync,
  disconnectGmail,
  getGmailConnectUrl,
  getGmailStatus,
  getSyncLog,
  importSync,
  previewEmailSync,
  syncGmailNow,
  type EmailSyncResponse,
  type SyncImportResponse,
  type SyncResult,
} from '../api/sync'
import { AppHeader } from '../components/AppHeader'
import { EmptyState } from '../components/EmptyState'
import { PageHeader } from '../components/PageHeader'
import { ListSkeleton } from '../components/Skeleton'
import { useToast } from '../components/useToast'
import {
  gmailCountsLine,
  gmailRedirectMessage,
  gmailStateChipClass,
  gmailStateLabel,
} from '../lib/gmailDisplay'
import {
  confidenceLabel,
  detectImportFormat,
  eventTypeLabel,
  importSummaryLines,
  isNoOpImport,
  outcomeChipClass,
  outcomeLabel,
} from '../lib/syncDisplay'
import { timeAgo } from '../lib/time'

function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null
  return (
    <div
      role="alert"
      className="mt-3 rounded-lg border border-danger/20 bg-danger-soft px-4 py-3 text-sm text-danger"
    >
      {describeApiError(error)}
    </div>
  )
}

function ResultLine({ result }: { result: SyncResult }) {
  return (
    <div className="flex flex-wrap items-start gap-x-3 gap-y-1 text-sm">
      <span className={outcomeChipClass(result.outcome)}>{outcomeLabel(result.outcome)}</span>
      <span className="min-w-0">
        {(result.company || result.role) && (
          <span className="font-medium text-ink">
            {[result.company, result.role].filter(Boolean).join(' · ')}
            {result.status && <span className="text-muted"> — {result.status}</span>}
          </span>
        )}
        <span className="block text-muted">{result.detail}</span>
        {result.outcome === 'duplicate' && result.prior_outcome && (
          <span className="block text-muted">
            Already applied earlier ({outcomeLabel(result.prior_outcome).toLowerCase()}) — nothing
            changed.
          </span>
        )}
      </span>
    </div>
  )
}

function GmailSection() {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [searchParams, setSearchParams] = useSearchParams()

  // The OAuth callback redirects back here with ?gmail=connected|cancelled|error.
  const redirectParam = searchParams.get('gmail')
  useEffect(() => {
    const message = gmailRedirectMessage(redirectParam)
    if (!message) return
    toast.show(message.text, message.isError ? 'error' : undefined)
    const next = new URLSearchParams(searchParams)
    next.delete('gmail')
    setSearchParams(next, { replace: true })
    queryClient.invalidateQueries({ queryKey: ['gmail-status'] })
  }, [redirectParam, searchParams, setSearchParams, toast, queryClient])

  const status = useQuery({ queryKey: ['gmail-status'], queryFn: getGmailStatus })
  const data = status.data

  const connectMutation = useMutation({
    mutationFn: getGmailConnectUrl,
    onSuccess: ({ authorization_url }) => {
      window.location.assign(authorization_url)
    },
  })

  const syncMutation = useMutation({
    mutationFn: syncGmailNow,
    onSuccess: (result) => {
      queryClient.setQueryData(['gmail-status'], result.status)
      queryClient.invalidateQueries({ queryKey: ['sync-log'] })
      queryClient.invalidateQueries({ queryKey: ['applications'] })
      toast.show(`Gmail sync: ${gmailCountsLine(result.counts)}`)
    },
  })

  const disconnectMutation = useMutation({
    mutationFn: disconnectGmail,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['gmail-status'] })
      toast.show('Gmail disconnected — stored tokens deleted.')
    },
  })

  const busy = connectMutation.isPending || syncMutation.isPending || disconnectMutation.isPending

  return (
    <section aria-label="Gmail sync" className="card p-5">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-semibold text-ink">Gmail sync</h2>
        {data && <span className={gmailStateChipClass(data)}>{gmailStateLabel(data)}</span>}
        {data?.connected && data.email_address && (
          <span className="text-sm text-muted">{data.email_address}</span>
        )}
      </div>
      <p className="mt-1 text-sm text-muted">
        Connect Gmail and OfferFlow reads recruiting mail — confirmations, assessments,
        interviews, offers, rejections — and keeps your board current automatically. The first
        sync scans the last 180 days; after that only new mail is checked.
      </p>
      <p className="mt-2 text-xs text-muted">
        Read-only access: OfferFlow can never send, label, or delete mail. Message bodies are
        read in memory to find the company, role, and status, then discarded — they are never
        stored. Disconnecting revokes access at Google and deletes the stored tokens.
      </p>

      {status.isLoading && <ListSkeleton rows={1} />}
      {status.isError && (
        <div className="mt-3">
          <ErrorNote error={status.error} />
          <button
            onClick={() => status.refetch()}
            className="btn btn-secondary btn-sm mt-2"
          >
            Try again
          </button>
        </div>
      )}

      {data && !data.configured && (
        <p className="mt-3 rounded-lg border border-line bg-subtle/50 px-4 py-3 text-sm text-muted">
          Gmail sync isn't configured on this server yet, so there's nothing to connect. The
          paste-an-email and import options below work without it.
        </p>
      )}

      {data?.configured && !data.connected && (
        <button
          onClick={() => connectMutation.mutate()}
          disabled={busy}
          className="btn btn-primary btn-sm mt-4"
        >
          {connectMutation.isPending ? 'Opening Google…' : 'Connect Gmail'}
        </button>
      )}

      {data?.connected && (
        <div className="mt-4">
          <dl className="grid gap-x-6 gap-y-1.5 text-sm sm:grid-cols-2">
            <div className="flex gap-2">
              <dt className="w-24 shrink-0 text-muted">Last sync</dt>
              <dd className="font-medium text-ink">
                {data.last_synced_at ? (
                  <span title={new Date(data.last_synced_at).toLocaleString()}>
                    {timeAgo(data.last_synced_at)}
                  </span>
                ) : (
                  'Never — run Sync now'
                )}
              </dd>
            </div>
            {data.last_sync_counts && (
              <div className="flex gap-2">
                <dt className="w-24 shrink-0 text-muted">Last result</dt>
                <dd className="font-medium text-ink">{gmailCountsLine(data.last_sync_counts)}</dd>
              </div>
            )}
          </dl>
          {data.last_sync_error && (
            <p role="alert" className="mt-2 text-sm text-warning">
              Last sync failed: {data.last_sync_error}
            </p>
          )}
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <button
              onClick={() => syncMutation.mutate()}
              disabled={busy}
              className="btn btn-primary btn-sm"
            >
              {syncMutation.isPending ? 'Syncing…' : 'Sync now'}
            </button>
            <button
              onClick={() => {
                if (
                  window.confirm(
                    'Disconnect Gmail? Access is revoked at Google and the stored tokens are deleted. Your applications stay as they are.',
                  )
                ) {
                  disconnectMutation.mutate()
                }
              }}
              disabled={busy}
              className="btn btn-secondary btn-sm"
            >
              {disconnectMutation.isPending ? 'Disconnecting…' : 'Disconnect'}
            </button>
          </div>
        </div>
      )}

      <ErrorNote
        error={connectMutation.error ?? syncMutation.error ?? disconnectMutation.error}
      />
    </section>
  )
}

function EmailSyncSection() {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [subject, setSubject] = useState('')
  const [sender, setSender] = useState('')
  const [body, setBody] = useState('')
  const [preview, setPreview] = useState<EmailSyncResponse | null>(null)
  const [confirmed, setConfirmed] = useState<EmailSyncResponse | null>(null)

  const input = { subject, body, sender }
  const hasContent = subject.trim() !== '' || body.trim() !== ''

  const edit = (setter: (value: string) => void) => (value: string) => {
    setter(value)
    // A stale preview must never be confirmed against edited text.
    setPreview(null)
    setConfirmed(null)
  }

  const previewMutation = useMutation({
    mutationFn: () => previewEmailSync(input),
    onSuccess: (data) => {
      setPreview(data)
      setConfirmed(null)
    },
  })

  const confirmMutation = useMutation({
    mutationFn: () => confirmEmailSync(input),
    onSuccess: (data) => {
      setConfirmed(data)
      setPreview(null)
      queryClient.invalidateQueries({ queryKey: ['sync-log'] })
      queryClient.invalidateQueries({ queryKey: ['applications'] })
      if (data.result) {
        toast.show(
          data.result.outcome === 'blocked' || data.result.outcome === 'duplicate'
            ? `Email sync: ${outcomeLabel(data.result.outcome).toLowerCase()}`
            : `Synced ${data.result.company ?? 'application'} — ${outcomeLabel(data.result.outcome).toLowerCase()}`,
          data.result.outcome === 'blocked' ? 'error' : undefined,
        )
      }
    },
  })

  const parsed = preview?.parse
  const unrecognized = parsed?.event_type === 'other'
  const busy = previewMutation.isPending || confirmMutation.isPending

  return (
    <section aria-label="Paste a recruiting email" className="card p-5">
      <h2 className="text-sm font-semibold text-ink">Paste a recruiting email</h2>
      <p className="mt-1 text-sm text-muted">
        Confirmation, assessment, interview, offer, or rejection — preview what OfferFlow reads
        from it before anything touches your board. Pasting the same email twice changes nothing.
      </p>

      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor="sync-email-subject" className="text-xs font-semibold tracking-wide text-muted uppercase">
            Subject
          </label>
          <input
            id="sync-email-subject"
            className="input mt-1.5 w-full"
            value={subject}
            onChange={(e) => edit(setSubject)(e.target.value)}
            maxLength={1000}
            placeholder="Next steps for your application"
          />
        </div>
        <div>
          <label htmlFor="sync-email-sender" className="text-xs font-semibold tracking-wide text-muted uppercase">
            From (optional)
          </label>
          <input
            id="sync-email-sender"
            className="input mt-1.5 w-full"
            value={sender}
            onChange={(e) => edit(setSender)(e.target.value)}
            maxLength={500}
            placeholder="recruiting@company.com"
          />
        </div>
      </div>
      <div className="mt-3">
        <label htmlFor="sync-email-body" className="text-xs font-semibold tracking-wide text-muted uppercase">
          Email body
        </label>
        <textarea
          id="sync-email-body"
          className="input mt-1.5 min-h-36 w-full"
          value={body}
          onChange={(e) => edit(setBody)(e.target.value)}
          maxLength={100_000}
          placeholder="Paste the full email text here…"
        />
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <button
          onClick={() => previewMutation.mutate()}
          disabled={!hasContent || busy}
          className="btn btn-secondary btn-sm"
        >
          {previewMutation.isPending ? 'Reading…' : 'Preview'}
        </button>
        {preview && !unrecognized && (
          <button
            onClick={() => confirmMutation.mutate()}
            disabled={busy}
            className="btn btn-primary btn-sm"
          >
            {confirmMutation.isPending ? 'Applying…' : 'Confirm import'}
          </button>
        )}
      </div>

      <ErrorNote error={previewMutation.error ?? confirmMutation.error} />

      {parsed && (
        <div className="mt-4 rounded-lg border border-line bg-subtle/50 px-4 py-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className={unrecognized ? 'chip chip-warning' : 'chip chip-brand'}>
              {eventTypeLabel(parsed.event_type)}
            </span>
            <span className="chip chip-neutral" title="How sure the parser is about this reading">
              Confidence {confidenceLabel(parsed.confidence)}
            </span>
          </div>
          <dl className="mt-3 grid gap-x-6 gap-y-1.5 text-sm sm:grid-cols-2">
            <div className="flex gap-2">
              <dt className="w-20 shrink-0 text-muted">Company</dt>
              <dd className="font-medium text-ink">{parsed.company ?? 'Not detected'}</dd>
            </div>
            <div className="flex gap-2">
              <dt className="w-20 shrink-0 text-muted">Role</dt>
              <dd className="font-medium text-ink">{parsed.role ?? 'Not detected'}</dd>
            </div>
            <div className="flex gap-2">
              <dt className="w-20 shrink-0 text-muted">Status</dt>
              <dd className="font-medium text-ink">{parsed.status ?? 'No status change'}</dd>
            </div>
            <div className="flex gap-2">
              <dt className="w-20 shrink-0 text-muted">Deadline</dt>
              <dd className="font-medium text-ink">{parsed.deadline ?? 'None found'}</dd>
            </div>
          </dl>
          {parsed.matched_signals.length > 0 && (
            <p className="mt-3 text-xs text-muted">
              Matched signals: {parsed.matched_signals.map((signal) => `“${signal}”`).join(', ')}
            </p>
          )}
          {unrecognized ? (
            <p className="mt-3 text-sm text-warning">
              This doesn't look like a recruiting status email, so confirming would apply nothing.
              Check that you pasted the right message.
            </p>
          ) : (
            <p className="mt-3 text-xs text-muted">
              Nothing has been applied yet. Confirm to update your board — sync only moves cards
              forward, and a refused change is reported, never forced.
            </p>
          )}
        </div>
      )}

      {confirmed?.result && (
        <div className="mt-4 rounded-lg border border-line px-4 py-3" role="status">
          <ResultLine result={confirmed.result} />
          {confirmed.result.application_id !== null && (
            <Link to="/dashboard" className="link mt-2 inline-block text-sm">
              See it on your board <span aria-hidden="true">→</span>
            </Link>
          )}
        </div>
      )}
    </section>
  )
}

const CSV_EXAMPLE = 'company,role,status,date_applied,deadline,location'
const JSON_EXAMPLE =
  '[{"company": "Stripe", "role": "Software Engineer Intern", "status": "Applied"}]'

function ImportSection() {
  const queryClient = useQueryClient()
  const toast = useToast()
  const fileRef = useRef<HTMLInputElement>(null)
  const [content, setContent] = useState('')
  const [format, setFormat] = useState<'csv' | 'json'>('csv')
  const [fileName, setFileName] = useState<string | null>(null)
  const [fileError, setFileError] = useState<string | null>(null)
  const [result, setResult] = useState<SyncImportResponse | null>(null)

  const importMutation = useMutation({
    mutationFn: () => importSync(format, content),
    onSuccess: (data) => {
      setResult(data)
      queryClient.invalidateQueries({ queryKey: ['sync-log'] })
      queryClient.invalidateQueries({ queryKey: ['applications'] })
      toast.show(
        isNoOpImport(data)
          ? 'Already imported — nothing changed'
          : 'Import finished — see the summary below',
      )
    },
  })

  const onFile = async (file: File | undefined) => {
    if (!file) return
    setFileError(null)
    try {
      const text = await file.text()
      setContent(text)
      setFormat(detectImportFormat(file.name, text))
      setFileName(file.name)
      setResult(null)
    } catch {
      setFileError(`Couldn't read ${file.name}. Try pasting its contents instead.`)
    }
  }

  const summaryLines = result ? importSummaryLines(result.summary) : []

  return (
    <section aria-label="Import applications from a file" className="card p-5">
      <h2 className="text-sm font-semibold text-ink">Import from CSV or JSON</h2>
      <p className="mt-1 text-sm text-muted">
        Bring a spreadsheet export or a JSON list. Rows merge with what you already track, and
        re-importing the same file is a no-op — edit a row (say, advance its status) and only
        that change applies.
      </p>

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <input
          ref={fileRef}
          type="file"
          accept=".csv,.json,text/csv,application/json"
          className="sr-only"
          aria-label="Choose a CSV or JSON file"
          onChange={(e) => {
            void onFile(e.target.files?.[0])
            e.target.value = ''
          }}
        />
        <button onClick={() => fileRef.current?.click()} className="btn btn-secondary btn-sm">
          Choose file
        </button>
        {fileName && <span className="text-sm text-muted">{fileName}</span>}
        <label htmlFor="sync-import-format" className="ml-auto text-sm text-muted">
          Format
        </label>
        <select
          id="sync-import-format"
          className="input input-sm w-auto"
          value={format}
          onChange={(e) => setFormat(e.target.value as 'csv' | 'json')}
        >
          <option value="csv">CSV</option>
          <option value="json">JSON</option>
        </select>
      </div>

      <div className="mt-3">
        <label htmlFor="sync-import-content" className="text-xs font-semibold tracking-wide text-muted uppercase">
          …or paste the contents
        </label>
        <textarea
          id="sync-import-content"
          className="input mt-1.5 min-h-32 w-full font-mono text-xs"
          value={content}
          onChange={(e) => {
            setContent(e.target.value)
            setResult(null)
            if (!fileName) setFormat(detectImportFormat(null, e.target.value))
          }}
          placeholder={format === 'csv' ? CSV_EXAMPLE : JSON_EXAMPLE}
          spellCheck={false}
        />
      </div>

      <div className="mt-3 space-y-1 text-xs text-muted">
        <p>
          CSV needs a header row with at least <code>company</code> and <code>role</code> (aliases
          like <code>employer</code>, <code>title</code>, <code>stage</code> work too):
        </p>
        <p className="overflow-x-auto rounded-md bg-subtle px-2.5 py-1.5 font-mono whitespace-nowrap">
          {CSV_EXAMPLE}
        </p>
        <p>
          JSON is a list of objects (or <code>{'{"applications": [...]}'}</code>) with the same
          field names:
        </p>
        <p className="overflow-x-auto rounded-md bg-subtle px-2.5 py-1.5 font-mono whitespace-nowrap">
          {JSON_EXAMPLE}
        </p>
        <p>Optional fields: status, date_applied, deadline, job_url, location, notes.</p>
      </div>

      <button
        onClick={() => importMutation.mutate()}
        disabled={content.trim() === '' || importMutation.isPending}
        className="btn btn-primary btn-sm mt-4"
      >
        {importMutation.isPending ? 'Importing…' : 'Import'}
      </button>

      {fileError && (
        <div role="alert" className="mt-3 rounded-lg border border-danger/20 bg-danger-soft px-4 py-3 text-sm text-danger">
          {fileError}
        </div>
      )}
      <ErrorNote error={importMutation.error} />

      {result && (
        <div className="mt-4 rounded-lg border border-line px-4 py-3" role="status">
          {summaryLines.length > 0 ? (
            <div className="flex flex-wrap gap-1.5">
              {summaryLines.map((line) => (
                <span key={line.outcome} className={outcomeChipClass(line.outcome)}>
                  {line.label}: {line.count}
                </span>
              ))}
            </div>
          ) : (
            <p className="text-sm text-muted">No rows were imported.</p>
          )}
          {isNoOpImport(result) && (
            <p className="mt-2 text-sm text-muted">
              Everything here was already on your board exactly as-is, so nothing changed. That's
              the re-import safeguard working, not an error.
            </p>
          )}
          {result.errors.length > 0 && (
            <ul className="mt-3 list-disc space-y-0.5 pl-5 text-sm text-warning">
              {result.errors.map((entry, index) => (
                <li key={index}>
                  {entry.row !== undefined && <>Row {entry.row}: </>}
                  {entry.error ?? 'Row skipped'}
                </li>
              ))}
            </ul>
          )}
          {result.results.length > 0 && (
            <ul className="mt-3 max-h-72 space-y-2.5 overflow-y-auto border-t border-line pt-3">
              {result.results.map((row, index) => (
                <li key={row.sync_event_id ?? index}>
                  <ResultLine result={row} />
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  )
}

function ActivitySection() {
  const log = useQuery({ queryKey: ['sync-log'], queryFn: () => getSyncLog(50) })
  const entries = log.data ?? []

  return (
    <section aria-label="Sync activity" className="card p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-ink">Sync activity</h2>
          <p className="mt-1 text-sm text-muted">
            Every automatic change — and every refused one — newest first. This is the audit trail
            behind “why did this card move?”
          </p>
        </div>
        <button
          onClick={() => log.refetch()}
          disabled={log.isFetching}
          className="btn btn-ghost btn-sm shrink-0"
        >
          {log.isFetching ? 'Refreshing…' : 'Refresh'}
        </button>
      </div>

      <div className="mt-4">
        {log.isLoading && <ListSkeleton rows={3} />}
        {log.isError && (
          <EmptyState
            title="Couldn't load sync activity"
            description={describeApiError(log.error)}
            action={
              <button onClick={() => log.refetch()} className="btn btn-primary btn-sm">
                Try again
              </button>
            }
          />
        )}
        {!log.isLoading && !log.isError && entries.length === 0 && (
          <EmptyState
            title="No sync activity yet"
            description="Paste a recruiting email or import a file above, and what happened — created, updated, duplicate, or blocked — will be recorded here."
          />
        )}
        {entries.length > 0 && (
          <ul className="divide-y divide-line">
            {entries.map((entry) => (
              <li key={entry.id} className="py-3 first:pt-0 last:pb-0">
                <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-sm">
                  <span className={outcomeChipClass(entry.outcome)}>
                    {outcomeLabel(entry.outcome)}
                  </span>
                  <span className="min-w-0 font-medium text-ink">
                    {[entry.company, entry.role].filter(Boolean).join(' · ') || 'Unknown application'}
                    {entry.status && <span className="font-normal text-muted"> — {entry.status}</span>}
                  </span>
                  <span
                    className="ml-auto shrink-0 text-xs text-muted"
                    title={new Date(entry.created_at).toLocaleString()}
                  >
                    {timeAgo(entry.created_at)}
                  </span>
                </div>
                <p className="mt-1 text-xs text-muted">
                  {entry.source} · {eventTypeLabel(entry.event_type)}
                  {entry.detail && <> — {entry.detail}</>}
                </p>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}

export function SyncPage() {
  return (
    <div className="min-h-screen bg-canvas">
      <AppHeader active="sync" />

      <main className="page max-w-4xl">
        <PageHeader
          title="Sync"
          description="Keep your board current without retyping: connect Gmail, paste a recruiting email, or import a spreadsheet — and see exactly what changed, or why a change was refused."
        />
        <div className="space-y-4">
          <GmailSection />
          <EmailSyncSection />
          <ImportSection />
          <ActivitySection />
        </div>
      </main>
    </div>
  )
}
