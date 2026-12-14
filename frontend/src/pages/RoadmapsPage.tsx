import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { describeApiError, isUnauthorized } from '../api/client'
import {
  getRoadmapProgress,
  setRoadmapStep,
  type RoadmapProgress,
} from '../api/ecosystem'
import { AppHeader } from '../components/AppHeader'
import { PageHeader } from '../components/PageHeader'
import { ListSkeleton } from '../components/Skeleton'
import { useToast } from '../components/useToast'
import { ROADMAPS } from '../data/ecosystem'
import { roadmapPercent } from '../lib/hub'

export function RoadmapsPage() {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [searchParams, setSearchParams] = useSearchParams()

  const selectedId = searchParams.get('roadmap')
  const roadmap = ROADMAPS.find((r) => r.id === selectedId) ?? ROADMAPS[0]

  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['roadmap-progress'],
    queryFn: getRoadmapProgress,
  })

  const completedIds = new Set(
    (data?.progress ?? [])
      .filter((row) => row.roadmap_id === roadmap.id)
      .map((row) => row.step_id),
  )
  // Only count steps that still exist in the curated content.
  const completedCount = roadmap.steps.filter((step) => completedIds.has(step.id)).length
  const percent = roadmapPercent(completedCount, roadmap.steps.length)
  const totalSteps = ROADMAPS.reduce((sum, r) => sum + r.steps.length, 0)

  const toggleMutation = useMutation({
    mutationFn: ({ stepId, completed }: { stepId: string; completed: boolean }) =>
      setRoadmapStep(roadmap.id, stepId, completed),
    onMutate: async ({ stepId, completed }) => {
      await queryClient.cancelQueries({ queryKey: ['roadmap-progress'] })
      const previous = queryClient.getQueryData<RoadmapProgress>(['roadmap-progress'])
      queryClient.setQueryData<RoadmapProgress>(['roadmap-progress'], (old) => {
        if (!old) return old
        const progress = completed
          ? [
              ...old.progress.filter(
                (row) => !(row.roadmap_id === roadmap.id && row.step_id === stepId),
              ),
              {
                roadmap_id: roadmap.id,
                step_id: stepId,
                completed_at: new Date().toISOString(),
              },
            ]
          : old.progress.filter(
              (row) => !(row.roadmap_id === roadmap.id && row.step_id === stepId),
            )
        const counts: Record<string, number> = {}
        for (const row of progress) counts[row.roadmap_id] = (counts[row.roadmap_id] ?? 0) + 1
        return { progress, counts, total_completed: progress.length }
      })
      return { previous }
    },
    onError: (_err, _vars, context) => {
      if (context?.previous) {
        queryClient.setQueryData(['roadmap-progress'], context.previous)
      }
      toast.show("Couldn't save that step — check your connection and try again", 'error')
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: ['roadmap-progress'] }),
  })

  return (
    <div className="min-h-screen bg-canvas">
      <AppHeader active="roadmaps" />

      <main className="page max-w-4xl">
        <PageHeader
          title="Roadmaps"
          description="Step-by-step paths for each track. Check steps off as you finish them — your progress is saved to your account."
        />

        <div
          className="-mx-4 mb-6 flex gap-2 overflow-x-auto px-4 pb-1 sm:mx-0 sm:flex-wrap sm:px-0"
          role="group"
          aria-label="Choose a roadmap"
        >
          {ROADMAPS.map((item) => {
            const done = item.steps.filter((step) =>
              (data?.progress ?? []).some(
                (row) => row.roadmap_id === item.id && row.step_id === step.id,
              ),
            ).length
            const isActive = item.id === roadmap.id
            return (
              <button
                key={item.id}
                type="button"
                aria-pressed={isActive}
                onClick={() => setSearchParams({ roadmap: item.id })}
                className={`btn shrink-0 ${isActive ? 'btn-primary' : 'btn-secondary'}`}
              >
                {item.title}
                <span className={isActive ? 'text-white/80' : 'text-muted'}>
                  {done}/{item.steps.length}
                </span>
              </button>
            )
          })}
        </div>

        {isLoading && <ListSkeleton rows={2} />}
        {isError && !isUnauthorized(error) && (
          <div
            role="alert"
            className="mb-6 rounded-lg border border-danger/20 bg-danger-soft px-4 py-3 text-sm text-danger"
          >
            {describeApiError(error)} Your saved progress couldn't load, so steps are read-only
            right now.
          </div>
        )}

        <section aria-label={`${roadmap.title} roadmap`} className="card p-5 sm:p-6">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <h2 className="text-lg font-semibold tracking-tight text-ink">{roadmap.title}</h2>
              <p className="mt-1 max-w-2xl text-sm text-muted">{roadmap.description}</p>
            </div>
            <span className="chip chip-brand shrink-0">
              {completedCount} of {roadmap.steps.length} steps · {percent}%
            </span>
          </div>

          <div
            className="mt-4 h-2 overflow-hidden rounded-full bg-subtle"
            role="progressbar"
            aria-label={`${roadmap.title} progress`}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={percent}
          >
            <div
              className="h-full rounded-full bg-brand-600 transition-[width] duration-300"
              style={{ width: `${percent}%` }}
            />
          </div>

          {roadmap.note && (
            <div className="mt-4 rounded-lg border border-warning/20 bg-warning-soft px-4 py-3 text-sm text-warning">
              {roadmap.note}
            </div>
          )}

          <ol className="mt-6 space-y-3">
            {roadmap.steps.map((step, index) => {
              const done = completedIds.has(step.id)
              const checkboxId = `step-${step.id}`
              return (
                <li
                  key={step.id}
                  className={`rounded-xl border p-4 transition-colors ${
                    done ? 'border-brand-200 bg-brand-50/50' : 'border-line bg-surface'
                  }`}
                >
                  <div className="flex items-start gap-3">
                    <input
                      id={checkboxId}
                      type="checkbox"
                      checked={done}
                      disabled={isLoading || isError || toggleMutation.isPending}
                      onChange={(event) =>
                        toggleMutation.mutate({ stepId: step.id, completed: event.target.checked })
                      }
                      className="mt-1 h-4 w-4 shrink-0 accent-brand-600"
                    />
                    <div className="min-w-0 flex-1">
                      <label htmlFor={checkboxId} className="cursor-pointer">
                        <span className="text-xs font-medium text-muted">Step {index + 1}</span>
                        <span
                          className={`block text-sm font-semibold ${
                            done ? 'text-muted line-through' : 'text-ink'
                          }`}
                        >
                          {step.title}
                        </span>
                      </label>
                      <p className="mt-1 text-sm text-ink-soft">{step.what}</p>
                      <div className="mt-3 flex flex-wrap items-center gap-1.5">
                        <span className="chip chip-neutral">{step.estimate}</span>
                        {step.resources.map((resource) => (
                          <a
                            key={resource.url + resource.label}
                            href={resource.url}
                            target="_blank"
                            rel="noreferrer"
                            className="chip chip-neutral transition-colors hover:border-brand-300 hover:text-brand-700"
                          >
                            {resource.label} <span aria-hidden="true">↗</span>
                          </a>
                        ))}
                        <Link to={step.offerflowFeature.path} className="chip chip-brand">
                          {step.offerflowFeature.label} <span aria-hidden="true">→</span>
                        </Link>
                      </div>
                    </div>
                  </div>
                </li>
              )
            })}
          </ol>

          {data && (
            <p className="mt-5 text-xs text-muted">
              Across all roadmaps you've completed {data.total_completed} of {totalSteps} steps.
              Progress is private to your account.
            </p>
          )}
        </section>
      </main>
    </div>
  )
}
