import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AnimatePresence, motion } from 'motion/react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  approveFlowJob,
  getFlowQueue,
  saveFlowDraft,
  skipFlowJob,
  type FlowCard,
  type SkipReason,
} from '../api/flow'
import { AppHeader } from '../components/AppHeader'
import { EmptyState } from '../components/EmptyState'
import { PageHeader } from '../components/PageHeader'
import { ListSkeleton } from '../components/Skeleton'
import { useToast } from '../components/useToast'
import { timeAgo } from '../lib/time'
import { JOB_TYPE_LABELS } from '../types/job'

const SPONSORSHIP_CHIP: Record<string, string> = {
  excluded: 'chip chip-danger',
  friendly: 'chip chip-brand',
  h1b_history: 'chip chip-brand',
  unstated: 'chip chip-neutral',
}

interface CardProps {
  card: FlowCard
  skipReasons: { value: SkipReason; label: string }[]
  index: number
}

function FlowCardView({ card, skipReasons, index }: CardProps) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const { job } = card
  const [draft, setDraft] = useState(card.draft_answer)
  const [reason, setReason] = useState<SkipReason>(skipReasons[0]?.value ?? 'other')
  const draftChanged = draft.trim() !== card.draft_answer.trim() && draft.trim() !== ''

  const refresh = () => queryClient.invalidateQueries({ queryKey: ['flow-queue'] })

  const approve = useMutation({
    mutationFn: () => approveFlowJob(job.id),
    onSuccess: (result) => {
      toast.show(
        result.already_approved
          ? `${job.company} is already tracked`
          : `Tracking ${job.company} — finish on the official posting`,
      )
      refresh()
      queryClient.invalidateQueries({ queryKey: ['applications'] })
    },
    onError: () => toast.show('Could not approve this role. Try again.', 'error'),
  })

  const skip = useMutation({
    mutationFn: () => skipFlowJob(job.id, reason),
    onSuccess: () => {
      toast.show(`Skipped ${job.company} — similar roles will rank lower`)
      refresh()
    },
    onError: () => toast.show('Could not skip this role. Try again.', 'error'),
  })

  const saveDraft = useMutation({
    mutationFn: () => saveFlowDraft(job.id, draft.trim()),
    onSuccess: () => {
      toast.show('Draft saved')
      refresh()
    },
    onError: () => toast.show('Could not save the draft. Try again.', 'error'),
  })

  const busy = approve.isPending || skip.isPending || saveDraft.isPending

  const onApprove = () => {
    // Open the tab inside the click so popup blockers allow it, then point
    // it at the official apply link once approval succeeds.
    const tab = window.open('about:blank', '_blank')
    approve.mutate(undefined, {
      onSuccess: (result) => {
        if (tab) tab.location.href = result.apply_url
        else window.open(result.apply_url, '_blank', 'noreferrer')
      },
      onError: () => tab?.close(),
    })
  }

  return (
    <motion.article
      layout
      initial={{ opacity: 0, y: 12 }}
      animate={{
        opacity: 1,
        y: 0,
        transition: { duration: 0.4, delay: Math.min(index, 8) * 0.04, ease: [0.2, 0.8, 0.2, 1] },
      }}
      exit={{ opacity: 0, x: -24, transition: { duration: 0.2 } }}
      className="card p-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
        <div className="min-w-0">
          <h3 className="font-semibold text-ink">{job.title}</h3>
          <p className="mt-0.5 text-sm text-muted">
            {job.company}
            {job.location && <span> · {job.location}</span>}
          </p>
        </div>
        <span className="shrink-0 text-xs text-muted">
          {timeAgo(job.posted_at ?? job.first_seen_at)}
        </span>
      </div>

      <div className="mt-3 flex flex-wrap gap-1.5">
        <span className="chip chip-neutral">{JOB_TYPE_LABELS[job.job_type]}</span>
        <span
          className={SPONSORSHIP_CHIP[job.sponsorship.status] ?? 'chip chip-neutral'}
          title={
            job.sponsorship.evidence
              ? `Evidence: “${job.sponsorship.evidence}” — always verify on the posting.`
              : 'The posting does not mention sponsorship — verify before applying.'
          }
        >
          {job.sponsorship.label}
        </span>
        <span
          className="chip chip-neutral"
          title={card.stay_score.evidence ?? 'Not in our H-1B employer dataset — no score guessed.'}
        >
          {card.stay_score.score !== null
            ? `Stay Score ${card.stay_score.score}/100`
            : 'Stay Score: no data'}
        </span>
      </div>

      {card.reasons.length > 0 && (
        <div className="mt-4">
          <h4 className="text-xs font-semibold tracking-wide text-muted uppercase">
            Why this matched
          </h4>
          <ul className="mt-1.5 list-disc space-y-0.5 pl-5 text-sm text-ink-soft">
            {card.reasons.map((reasonText) => (
              <li key={reasonText}>{reasonText}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="mt-4">
        <h4 className="text-xs font-semibold tracking-wide text-muted uppercase">
          Lead your resume with
        </h4>
        {card.project_picks.length > 0 ? (
          <ul className="mt-1.5 space-y-1 text-sm text-ink-soft">
            {card.project_picks.map((pick) => (
              <li key={pick.name}>
                <span className="font-medium text-ink">{pick.name}</span>
                <span className="text-muted"> — {pick.reason}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-1.5 text-sm text-muted">
            {card.projects_prompt}{' '}
            <Link to="/resumes" className="font-medium text-brand-700 underline">
              Add your resume
            </Link>
          </p>
        )}
      </div>

      <div className="mt-4">
        <label
          htmlFor={`flow-draft-${job.id}`}
          className="text-xs font-semibold tracking-wide text-muted uppercase"
        >
          Draft — “Why {job.company}?” Edit before use
          {card.draft_edited && <span className="ml-2 normal-case">(your edited version)</span>}
        </label>
        <textarea
          id={`flow-draft-${job.id}`}
          className="input mt-1.5 min-h-24 w-full"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          maxLength={4000}
        />
        {draftChanged && (
          <button
            onClick={() => saveDraft.mutate()}
            disabled={busy}
            className="btn btn-secondary btn-sm mt-2"
          >
            {saveDraft.isPending ? 'Saving…' : 'Save draft'}
          </button>
        )}
      </div>

      <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-line pt-4">
        <button onClick={onApprove} disabled={busy} className="btn btn-primary btn-sm">
          {approve.isPending ? 'Approving…' : 'Approve & open official posting'}
        </button>
        <a href={job.url} target="_blank" rel="noreferrer" className="btn btn-ghost btn-sm">
          View posting <span aria-hidden="true">↗</span>
        </a>
        <div className="ml-auto flex items-center gap-2">
          <label htmlFor={`flow-skip-${job.id}`} className="sr-only">
            Skip reason for {job.company}
          </label>
          <select
            id={`flow-skip-${job.id}`}
            className="input input-sm w-auto"
            value={reason}
            onChange={(e) => setReason(e.target.value as SkipReason)}
          >
            {skipReasons.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
          <button onClick={() => skip.mutate()} disabled={busy} className="btn btn-ghost btn-sm">
            {skip.isPending ? 'Skipping…' : 'Skip'}
          </button>
        </div>
      </div>
    </motion.article>
  )
}

export function FlowPage() {
  const queue = useQuery({ queryKey: ['flow-queue'], queryFn: () => getFlowQueue() })
  const items = queue.data?.items ?? []

  return (
    <div className="min-h-screen bg-canvas">
      <AppHeader active="flow" />

      <main className="page max-w-4xl">
        <PageHeader
          title="Flow"
          description={`Fresh roles from the last ${queue.data?.fresh_window_days ?? 14} days that don't exclude F-1/CPT students, ranked for you. Approve to track an application and open the official posting — nothing is ever submitted for you.`}
        />

        {queue.isLoading && <ListSkeleton rows={4} />}
        {queue.isError && (
          <EmptyState
            title="Couldn't load your queue"
            description="The server may be waking up. Give it a moment and try again."
            action={
              <button onClick={() => queue.refetch()} className="btn btn-primary btn-sm">
                Try again
              </button>
            }
          />
        )}
        {!queue.isLoading && !queue.isError && items.length === 0 && (
          <EmptyState
            title="Your queue is clear"
            description="No fresh F-1-open roles are waiting right now. New postings land here as they're discovered — check Discover for the full list."
            action={
              <Link to="/discover" className="btn btn-primary btn-sm">
                Browse Discover
              </Link>
            }
          />
        )}

        <div className="space-y-4">
          <AnimatePresence mode="popLayout" initial={false}>
            {items.map((card, index) => (
              <FlowCardView
                key={card.job.id}
                card={card}
                skipReasons={queue.data?.skip_reasons ?? []}
                index={index}
              />
            ))}
          </AnimatePresence>
        </div>
      </main>
    </div>
  )
}
