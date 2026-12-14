import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AnimatePresence } from 'motion/react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  createApplication,
  deleteApplication,
  getApplications,
  updateApplication,
} from '../api/applications'
import { getContacts } from '../api/contacts'
import { getRoadmapProgress } from '../api/ecosystem'
import { getLiveStats, getNews } from '../api/intelligence'
import { getResumes } from '../api/resumes'
import { getMyContribution } from '../api/truth'
import { AppHeader } from '../components/AppHeader'
import { ApplicationBoard } from '../components/ApplicationBoard'
import { ApplicationFormModal } from '../components/ApplicationFormModal'
import { BirthdayBanner } from '../components/BirthdayBanner'
import { EmptyState } from '../components/EmptyState'
import { OverviewStats } from '../components/OverviewStats'
import { PageHeader } from '../components/PageHeader'
import { Reveal } from '../components/Reveal'
import { BoardSkeleton, Skeleton } from '../components/Skeleton'
import { describeApiError, isUnauthorized } from '../api/client'
import { useToast } from '../components/useToast'
import { useAuth } from '../context/useAuth'
import { isBirthdayToday } from '../lib/birthday'
import { PROGRAMS, ROADMAPS } from '../data/ecosystem'
import { dueSoon } from '../lib/deadlines'
import { roadmapPercent } from '../lib/hub'
import type { Application, ApplicationInput } from '../types/application'

function greeting(): string {
  const hour = new Date().getHours()
  if (hour < 12) return 'Good morning'
  if (hour < 18) return 'Good afternoon'
  return 'Good evening'
}

export function DashboardPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const toast = useToast()
  const [modalState, setModalState] = useState<
    { mode: 'create' } | { mode: 'edit'; application: Application } | null
  >(null)

  const { data: applications, isLoading, isError, error } = useQuery({
    queryKey: ['applications'],
    queryFn: getApplications,
  })

  // Fetched here too (not just on their own pages) so the overview strip below
  // can tie all three domains together on one screen, and so Resumes/Contacts
  // feel instant when the user clicks through — React Query already has them cached.
  const { data: resumes } = useQuery({ queryKey: ['resumes'], queryFn: getResumes })
  const { data: contacts } = useQuery({ queryKey: ['contacts'], queryFn: getContacts })
  const { data: roadmapProgress } = useQuery({
    queryKey: ['roadmap-progress'],
    queryFn: getRoadmapProgress,
  })
  // Hub widgets: light and tolerant — if these fail, the cards show a quiet
  // fallback instead of an error banner.
  const { data: news } = useQuery({
    queryKey: ['intelligence-news', 'all'],
    queryFn: () => getNews(undefined, 30),
    retry: false,
    select: (data) => {
      const weekAgo = Date.now() - 7 * 86_400_000
      const thisWeek = data.items.filter(
        (item) => new Date(item.published_at).getTime() >= weekAgo,
      )
      return { thisWeekCount: thisWeek.length, latest: thisWeek[0] ?? data.items[0] }
    },
  })
  const { data: liveStats } = useQuery({
    queryKey: ['intelligence-stats'],
    queryFn: getLiveStats,
    retry: false,
  })
  const { data: contribution } = useQuery({
    queryKey: ['truth-my-contribution'],
    queryFn: getMyContribution,
    retry: false,
  })
  const latestNews = news?.latest

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['applications'] })

  const createMutation = useMutation({
    mutationFn: createApplication,
    onSuccess: (created) => {
      invalidate()
      setModalState(null)
      toast.show(`Added ${created.company}`)
    },
    onError: () => toast.show("Couldn't save the application", 'error'),
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: Partial<ApplicationInput> }) =>
      updateApplication(id, data),
    onSuccess: (updated, { data }) => {
      invalidate()
      setModalState(null)
      toast.show(data.status && Object.keys(data).length === 1 ? `Moved ${updated.company} to ${updated.status}` : 'Changes saved')
    },
    onError: () => toast.show("Couldn't save your changes", 'error'),
  })

  const deleteMutation = useMutation({
    mutationFn: deleteApplication,
    onSuccess: () => {
      invalidate()
      toast.show('Application deleted')
    },
  })

  function handleDelete(application: Application) {
    if (confirm(`Delete the ${application.company} application?`)) {
      deleteMutation.mutate(application.id)
    }
  }

  function handleStatusChange(application: Application, status: string) {
    updateMutation.mutate({ id: application.id, data: { status } })
  }

  function handleSubmit(data: ApplicationInput) {
    if (modalState?.mode === 'edit') {
      updateMutation.mutate({ id: modalState.application.id, data })
    } else {
      createMutation.mutate(data)
    }
  }

  const firstName = user?.full_name?.split(' ')[0]
  const openCreate = () => setModalState({ mode: 'create' })

  return (
    <div className="min-h-screen bg-canvas">
      <AppHeader active="dashboard" />

      <main className="page">
        {isBirthdayToday(user?.birthday) && <BirthdayBanner name={firstName} />}

        <PageHeader
          title={firstName ? `${greeting()}, ${firstName}` : 'Dashboard'}
          description="Your pipeline at a glance, from first application to signed offer."
          actions={
            <button onClick={openCreate} className="btn btn-primary">
              <span aria-hidden="true">+</span> Add application
            </button>
          }
        />


        {applications && dueSoon(applications).length > 0 && (
          <section aria-label="Deadlines due soon" className="card mb-6 p-5">
            <h2 className="text-sm font-semibold text-ink">Deadline radar</h2>
            <ul className="mt-3 space-y-2">
              {dueSoon(applications).slice(0, 5).map(({ application, daysUntil, label }) => (
                <li key={application.id} className="flex flex-wrap items-center justify-between gap-2 text-sm">
                  <span className="min-w-0 truncate">
                    <span className="font-medium text-ink">{application.company}</span>
                    <span className="text-muted"> · {application.role} · {application.status}</span>
                  </span>
                  <span className={daysUntil <= 1 ? 'chip chip-danger' : 'chip chip-warning'}>{label}</span>
                </li>
              ))}
            </ul>
          </section>
        )}

        {applications && (
          <OverviewStats
            applications={applications}
            resumes={resumes ?? []}
            contacts={contacts ?? []}
          />
        )}

        <Reveal>
        <div className="mb-6 grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          <section aria-label="What changed this week" className="card p-5">
            <div className="flex items-start justify-between gap-3">
              <h2 className="text-sm font-semibold text-ink">What changed this week</h2>
              <Link to="/intelligence" className="link shrink-0 text-sm">
                Intelligence <span aria-hidden="true">→</span>
              </Link>
            </div>
            {news ? (
              <>
                <p className="mt-2 text-sm text-muted">
                  <span className="font-medium text-ink">{news.thisWeekCount}</span> visa
                  &amp; policy update{news.thisWeekCount === 1 ? '' : 's'} in the last 7
                  days.
                </p>
                {latestNews && (
                  <p className="mt-2 line-clamp-2 text-sm text-muted">
                    Latest:{' '}
                    <a
                      href={latestNews.url}
                      target="_blank"
                      rel="noreferrer"
                      className="link"
                    >
                      {latestNews.title}
                    </a>
                  </p>
                )}
              </>
            ) : (
              <p className="mt-2 text-sm text-muted">
                Visa and policy changes that affect F-1 students, as they're published.
              </p>
            )}
          </section>

          <section aria-label="Live openings" className="card p-5">
            <div className="flex items-start justify-between gap-3">
              <h2 className="text-sm font-semibold text-ink">Live openings</h2>
              <Link to="/live" className="link shrink-0 text-sm">
                View live <span aria-hidden="true">→</span>
              </Link>
            </div>
            {liveStats ? (
              <p className="mt-2 text-sm text-muted">
                <span className="font-medium text-ink">{liveStats.openings_today}</span> new
                openings today across {liveStats.sources_monitored} monitored sources, checked
                about every minute.
              </p>
            ) : (
              <p className="mt-2 text-sm text-muted">
                Fresh postings from monitored company boards, checked about every minute.
              </p>
            )}
          </section>

          <section aria-label="Truth Engine contribution" className="card p-5">
            <div className="flex items-start justify-between gap-3">
              <h2 className="text-sm font-semibold text-ink">Truth Engine</h2>
              <Link to="/truth" className="link shrink-0 text-sm">
                Explore <span aria-hidden="true">→</span>
              </Link>
            </div>
            {contribution?.opted_in ? (
              <p className="mt-2 text-sm text-muted">
                You've contributed{' '}
                <span className="font-medium text-ink">
                  {contribution.outcomes_contributed}
                </span>{' '}
                anonymized outcomes.
                {contribution.unlocked
                  ? ' Company statistics are unlocked for you.'
                  : ' Keep applying to unlock full company statistics.'}
              </p>
            ) : (
              <p className="mt-2 text-sm text-muted">
                See real response and offer rates by company.{' '}
                <Link to="/settings" className="link">
                  Opt in to share anonymously
                </Link>{' '}
                to help unlock them.
              </p>
            )}
          </section>

          <section aria-label="Sync your applications" className="card p-5">
            <div className="flex items-start justify-between gap-3">
              <h2 className="text-sm font-semibold text-ink">Sync</h2>
              <Link to="/sync" className="link shrink-0 text-sm">
                Open sync <span aria-hidden="true">→</span>
              </Link>
            </div>
            <p className="mt-2 text-sm text-muted">
              Paste a recruiting email or import a CSV/JSON file and your board updates itself —
              with a preview first and an activity log of every change.
            </p>
          </section>
        </div>
        </Reveal>

        <Reveal delay={0.08}>
        <div className="mb-6 grid gap-4 sm:grid-cols-2">
          <section aria-label="Your roadmap progress" className="card p-5">
            <div className="flex items-start justify-between gap-3">
              <h2 className="text-sm font-semibold text-ink">Your roadmap progress</h2>
              <Link to="/roadmaps" className="link shrink-0 text-sm">
                Open roadmaps <span aria-hidden="true">→</span>
              </Link>
            </div>
            {roadmapProgress ? (
              <>
                <p className="mt-2 text-sm text-muted">
                  {roadmapProgress.total_completed} of{' '}
                  {ROADMAPS.reduce((sum, roadmap) => sum + roadmap.steps.length, 0)} steps done
                  across {ROADMAPS.length} tracks.
                </p>
                <ul className="mt-3 space-y-2.5">
                  {ROADMAPS.map((roadmap) => {
                    const done = roadmap.steps.filter((step) =>
                      roadmapProgress.progress.some(
                        (row) => row.roadmap_id === roadmap.id && row.step_id === step.id,
                      ),
                    ).length
                    const percent = roadmapPercent(done, roadmap.steps.length)
                    return (
                      <li key={roadmap.id}>
                        <Link
                          to={`/roadmaps?roadmap=${roadmap.id}`}
                          className="flex items-center gap-3 text-sm"
                          aria-label={`${roadmap.title}: ${done} of ${roadmap.steps.length} steps done`}
                        >
                          <span className="w-36 shrink-0 truncate font-medium text-ink-soft">
                            {roadmap.title}
                          </span>
                          <span
                            className="h-1.5 flex-1 overflow-hidden rounded-full bg-subtle"
                            role="progressbar"
                            aria-valuemin={0}
                            aria-valuemax={100}
                            aria-valuenow={percent}
                            aria-label={`${roadmap.title} progress`}
                          >
                            <span
                              className="block h-full rounded-full bg-brand-600"
                              style={{ width: `${percent}%` }}
                            />
                          </span>
                          <span className="w-12 shrink-0 text-right text-xs tabular-nums text-muted">
                            {done}/{roadmap.steps.length}
                          </span>
                        </Link>
                      </li>
                    )
                  })}
                </ul>
                {roadmapProgress.total_completed === 0 && (
                  <p className="mt-3 text-xs text-muted">
                    Pick a track and check off your first step — progress saves to your account.
                  </p>
                )}
              </>
            ) : (
              <p className="mt-2 text-sm text-muted">
                Step-by-step paths for SWE, data, ML/AI, security, product, and F-1 work
                authorization.
              </p>
            )}
          </section>

          <section aria-label="Programs and community" className="card p-5">
            <div className="flex items-start justify-between gap-3">
              <h2 className="text-sm font-semibold text-ink">Programs &amp; community</h2>
              <Link to="/community" className="link shrink-0 text-sm">
                Browse <span aria-hidden="true">→</span>
              </Link>
            </div>
            <p className="mt-2 text-sm text-muted">
              {PROGRAMS.length} programs and communities in the directory —{' '}
              {PROGRAMS.filter((program) => program.mentorship).length} with structured
              mentorship, from CodePath and ColorStack to ADPList. Cycles change every year, so
              verify current dates and eligibility at the source.
            </p>
            <div className="mt-3 flex flex-wrap gap-1.5">
              <Link to="/community" className="chip chip-neutral">
                Find a mentor
              </Link>
              <Link to="/community" className="chip chip-neutral">
                Become a mentor
              </Link>
              <Link to="/housing" className="chip chip-neutral">
                Housing &amp; roommates
              </Link>
            </div>
          </section>
        </div>
        </Reveal>

        {isLoading && (
          <>
            <div className="mb-8 grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line lg:grid-cols-4">
              {Array.from({ length: 4 }, (_, i) => (
                <div key={i} className="space-y-3 bg-surface p-5">
                  <Skeleton className="h-3 w-24" />
                  <Skeleton className="h-7 w-12" />
                  <Skeleton className="h-3 w-20" />
                </div>
              ))}
            </div>
            <BoardSkeleton />
          </>
        )}
        {isError && !isUnauthorized(error) && (
          <div className="rounded-lg border border-danger/20 bg-danger-soft px-4 py-3 text-sm text-danger">
            {describeApiError(error)}
          </div>
        )}
        {applications && applications.length === 0 && (
          <EmptyState
            title="No applications yet"
            description="Add the first role you've applied to and it will show up on your board."
            action={
              <button onClick={openCreate} className="btn btn-primary">
                Add your first application
              </button>
            }
          />
        )}
        {applications && applications.length > 0 && (
          <ApplicationBoard
            applications={applications}
            onEdit={(application) => setModalState({ mode: 'edit', application })}
            onDelete={handleDelete}
            onStatusChange={handleStatusChange}
          />
        )}
      </main>

      <AnimatePresence>
        {modalState && (
          <ApplicationFormModal
            initial={modalState.mode === 'edit' ? modalState.application : undefined}
            onSubmit={handleSubmit}
            onClose={() => setModalState(null)}
            isSaving={createMutation.isPending || updateMutation.isPending}
          />
        )}
      </AnimatePresence>
    </div>
  )
}
