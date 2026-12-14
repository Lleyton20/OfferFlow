import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { describeApiError } from '../api/client'
import {
  createOutcome,
  deleteOutcome,
  flagOutcome,
  getMyOutcomes,
  getOutcomes,
  updateOutcome,
  type MyOutcomeWin,
  type OutcomeType,
  type OutcomeWinInput,
} from '../api/outcomes'
import { AppHeader } from '../components/AppHeader'
import { EmptyState } from '../components/EmptyState'
import { Logo } from '../components/Logo'
import { OutcomeWinCard } from '../components/OutcomeWinCard'
import { PageHeader } from '../components/PageHeader'
import { ListSkeleton } from '../components/Skeleton'
import { Switch } from '../components/Switch'
import { useToast } from '../components/useToast'
import { useAuth } from '../context/useAuth'

const SEASONS = ['Spring', 'Summer', 'Fall', 'Winter'] as const

const STATUS_LABELS: Record<MyOutcomeWin['status'], string> = {
  visible: 'On the wall',
  flagged: 'Hidden — under review',
  hidden: 'Hidden by a moderator',
}

interface FormState {
  displayName: string
  isAnonymous: boolean
  school: string
  company: string
  role: string
  seasonTerm: (typeof SEASONS)[number]
  seasonYear: string
  outcomeType: OutcomeType
  note: string
}

function toInput(form: FormState): OutcomeWinInput {
  return {
    display_name: form.isAnonymous ? null : form.displayName.trim() || null,
    is_anonymous: form.isAnonymous,
    school: form.school.trim(),
    company: form.company.trim(),
    role: form.role.trim(),
    season: `${form.seasonTerm} ${form.seasonYear.trim()}`,
    outcome_type: form.outcomeType,
    note: form.note.trim() || null,
  }
}

function fromWin(win: MyOutcomeWin): FormState {
  const [term, year] = win.season.split(' ')
  return {
    displayName: win.display_name ?? '',
    isAnonymous: win.is_anonymous,
    school: win.school,
    company: win.company,
    role: win.role,
    seasonTerm: (SEASONS as readonly string[]).includes(term)
      ? (term as FormState['seasonTerm'])
      : 'Summer',
    seasonYear: year ?? '',
    outcomeType: win.outcome_type,
    note: win.note ?? '',
  }
}

export function OutcomesPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const toast = useToast()

  const wall = useQuery({ queryKey: ['outcomes'], queryFn: () => getOutcomes() })
  const mine = useQuery({
    queryKey: ['outcomes-mine'],
    queryFn: getMyOutcomes,
    enabled: Boolean(user),
  })

  const [editing, setEditing] = useState<MyOutcomeWin | null>(null)
  const [form, setForm] = useState<FormState>(() => ({
    displayName: '',
    isAnonymous: false,
    school: '',
    company: '',
    role: '',
    seasonTerm: 'Summer',
    seasonYear: String(new Date().getFullYear() + 1),
    outcomeType: 'internship',
    note: '',
  }))
  const [formError, setFormError] = useState<string | null>(null)

  // Prefill from the profile once it loads; never overwrite typed text.
  const [prefilledFor, setPrefilledFor] = useState<number | null>(null)
  if (user && !editing && prefilledFor !== user.id) {
    setPrefilledFor(user.id)
    setForm((f) => ({
      ...f,
      displayName: f.displayName || user.full_name || '',
      school: f.school || user.university || '',
    }))
  }

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ['outcomes'] })
    queryClient.invalidateQueries({ queryKey: ['outcomes-mine'] })
  }

  const save = useMutation({
    mutationFn: (input: OutcomeWinInput) =>
      editing ? updateOutcome(editing.id, input) : createOutcome(input),
    onSuccess: (win) => {
      toast.show(
        editing
          ? 'Win updated'
          : win.status === 'visible'
            ? 'Your win is on the wall'
            : 'Win saved',
      )
      setEditing(null)
      setForm((f) => ({ ...f, company: '', role: '', note: '' }))
      refresh()
    },
    onError: (err) => setFormError(describeApiError(err)),
  })

  const remove = useMutation({
    mutationFn: deleteOutcome,
    onSuccess: () => {
      toast.show('Win deleted')
      refresh()
    },
    onError: () => toast.show('Could not delete this win. Try again.', 'error'),
  })

  const flag = useMutation({
    mutationFn: (id: number) => flagOutcome(id),
    onSuccess: () => {
      toast.show('Reported — hidden pending review. Thank you.')
      refresh()
    },
    onError: (err) => toast.show(describeApiError(err), 'error'),
  })

  const startEdit = (win: MyOutcomeWin) => {
    setEditing(win)
    setForm(fromWin(win))
    setFormError(null)
    document.getElementById('share-your-win')?.scrollIntoView({ behavior: 'smooth' })
  }

  const onSubmit = (event: FormEvent) => {
    event.preventDefault()
    setFormError(null)
    if (!form.isAnonymous && !form.displayName.trim()) {
      setFormError('Add a display name, or switch on “Post anonymously”.')
      return
    }
    if (!/^\d{4}$/.test(form.seasonYear.trim())) {
      setFormError('Season year must be four digits, like 2027.')
      return
    }
    save.mutate(toInput(form))
  }

  const myIds = new Set((mine.data ?? []).map((win) => win.id))
  const wins = wall.data?.items ?? []

  return (
    <div className="min-h-screen bg-canvas">
      {user ? (
        <AppHeader active="outcomes" />
      ) : (
        <header className="sticky top-0 z-20 border-b border-line bg-canvas/80 backdrop-blur-md">
          <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6">
            <Logo />
            <nav className="flex items-center gap-2">
              <Link to="/login" className="btn btn-ghost">
                Sign in
              </Link>
              <Link to="/register" className="btn btn-primary">
                Get started
              </Link>
            </nav>
          </div>
        </header>
      )}

      <main className="page">
        <PageHeader
          title="Outcomes wall"
          description="Real offers and internships, shared by the students who landed them. Every post is opt-in — nothing here is copied from anyone's tracker."
        />

        {wall.isPending ? (
          <ListSkeleton rows={3} />
        ) : wall.isError ? (
          <EmptyState
            title="Couldn't load the wall"
            description={describeApiError(wall.error)}
            action={
              <button type="button" className="btn btn-secondary" onClick={() => wall.refetch()}>
                Try again
              </button>
            }
          />
        ) : wins.length === 0 ? (
          <EmptyState
            title="Be the first to share a win"
            description="No wins posted yet — and we won't invent any. When a student lands an offer and chooses to share it, it will appear here."
            action={
              user ? (
                <a href="#share-your-win" className="btn btn-primary">
                  Share your win
                </a>
              ) : (
                <Link to="/register" className="btn btn-primary">
                  Create a free account
                </Link>
              )
            }
          />
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {wins.map((win) => (
              <OutcomeWinCard
                key={win.id}
                win={win}
                action={
                  user && !myIds.has(win.id) ? (
                    <button
                      type="button"
                      className="link-muted shrink-0 text-xs"
                      disabled={flag.isPending}
                      onClick={() => {
                        if (window.confirm('Report this win? It will be hidden pending review.')) {
                          flag.mutate(win.id)
                        }
                      }}
                    >
                      Report
                    </button>
                  ) : undefined
                }
              />
            ))}
          </div>
        )}

        {user && (mine.data?.length ?? 0) > 0 && (
          <section aria-labelledby="your-wins-heading" className="mt-12">
            <h2 id="your-wins-heading" className="text-lg font-semibold text-ink">
              Your wins
            </h2>
            <ul className="mt-4 space-y-3">
              {mine.data?.map((win) => (
                <li
                  key={win.id}
                  className="card flex flex-wrap items-center justify-between gap-3 p-4"
                >
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-ink">
                      {win.company} · {win.role}
                    </p>
                    <p className="mt-0.5 text-xs text-muted">
                      {win.season} ·{' '}
                      {win.is_anonymous ? 'Posted anonymously' : win.display_name}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <span
                      className={win.status === 'visible' ? 'chip chip-brand' : 'chip chip-warning'}
                    >
                      {STATUS_LABELS[win.status]}
                    </span>
                    <button type="button" className="btn btn-secondary btn-sm" onClick={() => startEdit(win)}>
                      Edit
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      disabled={remove.isPending}
                      onClick={() => {
                        if (window.confirm('Delete this win from the wall?')) {
                          remove.mutate(win.id)
                        }
                      }}
                    >
                      Delete
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        )}

        <section id="share-your-win" aria-labelledby="share-heading" className="mt-12">
          {user ? (
            <form onSubmit={onSubmit} className="card mx-auto max-w-2xl p-6">
              <h2 id="share-heading" className="text-lg font-semibold text-ink">
                {editing ? 'Edit your win' : 'Share your win'}
              </h2>
              <p className="mt-1 text-sm text-muted">
                Posted publicly on this wall and the landing page, exactly as you write it.
                You can edit or delete it any time.
              </p>

              <div className="mt-5 grid gap-4 sm:grid-cols-2">
                <label className="field">
                  <span className="label">Display name</span>
                  <input
                    className="input"
                    value={form.displayName}
                    disabled={form.isAnonymous}
                    maxLength={80}
                    placeholder={user.full_name || 'Your name'}
                    onChange={(e) => setForm({ ...form, displayName: e.target.value })}
                  />
                </label>
                <div className="field">
                  <span className="label">Post anonymously</span>
                  <span className="flex items-center gap-2.5 pt-1.5">
                    <Switch
                      checked={form.isAnonymous}
                      label="Post anonymously"
                      onChange={(checked) => setForm({ ...form, isAnonymous: checked })}
                    />
                    <span className="text-sm text-muted">
                      {form.isAnonymous ? 'Shown as “Anonymous student”' : 'Shown with your name'}
                    </span>
                  </span>
                </div>
                <label className="field">
                  <span className="label">School</span>
                  <input
                    className="input"
                    required
                    maxLength={120}
                    placeholder={user.university ?? 'Your university'}
                    value={form.school}
                    onChange={(e) => setForm({ ...form, school: e.target.value })}
                  />
                </label>
                <label className="field">
                  <span className="label">Company</span>
                  <input
                    className="input"
                    required
                    maxLength={120}
                    value={form.company}
                    onChange={(e) => setForm({ ...form, company: e.target.value })}
                  />
                </label>
                <label className="field">
                  <span className="label">Role</span>
                  <input
                    className="input"
                    required
                    maxLength={120}
                    placeholder="Software Engineer Intern"
                    value={form.role}
                    onChange={(e) => setForm({ ...form, role: e.target.value })}
                  />
                </label>
                <div className="field">
                  <span className="label">Season</span>
                  <span className="flex gap-2">
                    <select
                      className="input"
                      aria-label="Season term"
                      value={form.seasonTerm}
                      onChange={(e) =>
                        setForm({ ...form, seasonTerm: e.target.value as FormState['seasonTerm'] })
                      }
                    >
                      {SEASONS.map((term) => (
                        <option key={term} value={term}>
                          {term}
                        </option>
                      ))}
                    </select>
                    <input
                      className="input w-24"
                      aria-label="Season year"
                      inputMode="numeric"
                      maxLength={4}
                      value={form.seasonYear}
                      onChange={(e) => setForm({ ...form, seasonYear: e.target.value })}
                    />
                  </span>
                </div>
                <label className="field">
                  <span className="label">Outcome</span>
                  <select
                    className="input"
                    value={form.outcomeType}
                    onChange={(e) =>
                      setForm({ ...form, outcomeType: e.target.value as OutcomeType })
                    }
                  >
                    <option value="internship">Internship</option>
                    <option value="offer">Offer</option>
                  </select>
                </label>
                <label className="field sm:col-span-2">
                  <span className="label">Note (optional)</span>
                  <textarea
                    className="input"
                    rows={2}
                    maxLength={280}
                    placeholder="Anything you'd tell a student still searching?"
                    value={form.note}
                    onChange={(e) => setForm({ ...form, note: e.target.value })}
                  />
                </label>
              </div>

              {formError && (
                <p role="alert" className="mt-4 text-sm text-danger">
                  {formError}
                </p>
              )}

              <div className="mt-6 flex items-center gap-2">
                <button type="submit" className="btn btn-primary" disabled={save.isPending}>
                  {save.isPending ? 'Saving…' : editing ? 'Save changes' : 'Post to the wall'}
                </button>
                {editing && (
                  <button
                    type="button"
                    className="btn btn-ghost"
                    onClick={() => {
                      setEditing(null)
                      setFormError(null)
                    }}
                  >
                    Cancel edit
                  </button>
                )}
              </div>
            </form>
          ) : (
            <EmptyState
              title="Landed something? Share it"
              description="Sign in to post your win to the wall — with your name, or anonymously."
              action={
                <Link to="/login" className="btn btn-primary">
                  Sign in to share your win
                </Link>
              }
            />
          )}
        </section>
      </main>
    </div>
  )
}
