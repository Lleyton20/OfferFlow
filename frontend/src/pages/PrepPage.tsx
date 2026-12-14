import { useEffect, useState, type FormEvent } from 'react'
import { AppHeader } from '../components/AppHeader'
import { EmptyState } from '../components/EmptyState'
import { PageHeader } from '../components/PageHeader'
import { useToast } from '../components/useToast'
import { PREP_TRACKS, STAR_COMPETENCIES } from '../data/prep'

interface StarStory {
  id: string
  competency: string
  situation: string
  task: string
  action: string
  result: string
  updated_at: string
}

const STORAGE_KEY = 'offerflow.star-stories.v1'

function loadStories(): StarStory[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return []
    const parsed: unknown = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return parsed.filter(
      (story): story is StarStory =>
        typeof story === 'object' &&
        story !== null &&
        typeof (story as StarStory).id === 'string' &&
        typeof (story as StarStory).competency === 'string' &&
        typeof (story as StarStory).situation === 'string',
    )
  } catch {
    return []
  }
}

const EMPTY_FORM = { competency: STAR_COMPETENCIES[0] as string, situation: '', task: '', action: '', result: '' }

function StarBank() {
  const toast = useToast()
  const [stories, setStories] = useState<StarStory[]>(loadStories)
  const [form, setForm] = useState(EMPTY_FORM)
  const [editingId, setEditingId] = useState<string | null>(null)

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(stories))
    } catch {
      // Storage full or blocked — stories stay in memory for this session.
    }
  }, [stories])

  function resetForm() {
    setForm(EMPTY_FORM)
    setEditingId(null)
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    const cleaned = {
      competency: form.competency,
      situation: form.situation.trim(),
      task: form.task.trim(),
      action: form.action.trim(),
      result: form.result.trim(),
    }
    if (!cleaned.situation || !cleaned.action || !cleaned.result) {
      toast.show('Fill in at least Situation, Action, and Result', 'error')
      return
    }
    if (editingId) {
      setStories((prev) =>
        prev.map((story) =>
          story.id === editingId
            ? { ...story, ...cleaned, updated_at: new Date().toISOString() }
            : story,
        ),
      )
      toast.show('Story updated')
    } else {
      setStories((prev) => [
        {
          id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
          ...cleaned,
          updated_at: new Date().toISOString(),
        },
        ...prev,
      ])
      toast.show('Story saved')
    }
    resetForm()
  }

  function startEdit(story: StarStory) {
    setEditingId(story.id)
    setForm({
      competency: story.competency,
      situation: story.situation,
      task: story.task,
      action: story.action,
      result: story.result,
    })
  }

  function handleDelete(story: StarStory) {
    if (confirm(`Delete your ${story.competency} story? This only removes it from this browser.`)) {
      setStories((prev) => prev.filter((s) => s.id !== story.id))
      if (editingId === story.id) resetForm()
      toast.show('Story deleted')
    }
  }

  const fields: { key: 'situation' | 'task' | 'action' | 'result'; label: string; hint: string }[] = [
    { key: 'situation', label: 'Situation', hint: 'Where were you, and what was going on?' },
    { key: 'task', label: 'Task', hint: 'What were you responsible for? (optional)' },
    { key: 'action', label: 'Action', hint: 'What did you personally do?' },
    { key: 'result', label: 'Result', hint: 'How did it turn out? Numbers help.' },
  ]

  return (
    <section aria-label="STAR story bank" className="mt-10">
      <h2 className="text-base font-semibold text-ink">STAR story bank</h2>
      <p className="mt-1 text-sm text-muted">
        Behavioral answers you'll reuse everywhere. Stories are stored{' '}
        <span className="font-medium text-ink">only in this browser</span> (local storage) —
        they never leave your device, aren't synced to your account, and clearing site data
        deletes them.
      </p>

      <form onSubmit={handleSubmit} className="card mt-4 space-y-4 p-5">
        <h3 className="text-sm font-semibold text-ink">
          {editingId ? 'Edit story' : 'Add a story'}
        </h3>
        <div className="field">
          <label className="label" htmlFor="star-competency">
            Competency
          </label>
          <select
            id="star-competency"
            value={form.competency}
            onChange={(e) => setForm({ ...form, competency: e.target.value })}
            className="input sm:max-w-xs"
          >
            {STAR_COMPETENCIES.map((competency) => (
              <option key={competency} value={competency}>
                {competency}
              </option>
            ))}
          </select>
        </div>
        {fields.map(({ key, label, hint }) => (
          <div className="field" key={key}>
            <label className="label" htmlFor={`star-${key}`}>
              {label}
            </label>
            <textarea
              id={`star-${key}`}
              value={form[key]}
              onChange={(e) => setForm({ ...form, [key]: e.target.value })}
              rows={3}
              placeholder={hint}
              className="input resize-y"
            />
          </div>
        ))}
        <div className="flex flex-wrap gap-2">
          <button type="submit" className="btn btn-primary">
            {editingId ? 'Save changes' : 'Save story'}
          </button>
          {editingId && (
            <button type="button" onClick={resetForm} className="btn btn-secondary">
              Cancel editing
            </button>
          )}
        </div>
      </form>

      <div className="mt-4">
        {stories.length === 0 ? (
          <EmptyState
            title="No stories yet"
            description="Add your first STAR story above — one strong story per competency covers most behavioral rounds."
          />
        ) : (
          <ul className="space-y-3">
            {stories.map((story) => (
              <li key={story.id} className="card p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="chip chip-brand">{story.competency}</span>
                  <span className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => startEdit(story)}
                      className="btn btn-secondary btn-sm"
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDelete(story)}
                      className="btn btn-ghost btn-sm text-danger hover:text-danger"
                    >
                      Delete
                    </button>
                  </span>
                </div>
                <dl className="mt-3 space-y-2 text-sm">
                  {(
                    [
                      ['Situation', story.situation],
                      ['Task', story.task],
                      ['Action', story.action],
                      ['Result', story.result],
                    ] as const
                  )
                    .filter(([, value]) => value)
                    .map(([label, value]) => (
                      <div key={label} className="flex gap-2">
                        <dt className="w-20 shrink-0 font-medium text-ink-soft">{label}</dt>
                        <dd className="min-w-0 whitespace-pre-wrap text-muted">{value}</dd>
                      </div>
                    ))}
                </dl>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}

export function PrepPage() {
  const [track, setTrack] = useState(PREP_TRACKS[0].track)
  const selected = PREP_TRACKS.find((t) => t.track === track) ?? PREP_TRACKS[0]

  return (
    <div className="min-h-screen bg-canvas">
      <AppHeader active="prep" />
      <main className="page max-w-4xl">
        <PageHeader
          title="Interview Prep"
          description="The OA patterns that actually show up for your track, mock questions to rehearse out loud, and a STAR story bank for behavioral rounds."
        />

        <div className="mb-6 flex gap-1.5 overflow-x-auto pb-1" aria-label="Choose your track">
          {PREP_TRACKS.map((t) => (
            <button
              key={t.track}
              type="button"
              aria-pressed={track === t.track}
              onClick={() => setTrack(t.track)}
              className={`shrink-0 rounded-full px-3 py-1.5 text-xs font-medium ring-1 ring-inset transition-colors ${
                track === t.track
                  ? 'bg-brand-600 text-white ring-brand-600'
                  : 'bg-surface text-muted ring-line hover:text-ink'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          <section aria-label={`${selected.label} OA patterns`} className="card p-5">
            <h2 className="text-sm font-semibold text-ink">OA patterns — {selected.label}</h2>
            <ul className="mt-3 divide-y divide-line">
              {selected.oaPatterns.map((pattern) => (
                <li key={pattern.pattern} className="py-3 first:pt-0 last:pb-0">
                  <p className="text-sm font-medium text-ink">{pattern.pattern}</p>
                  <p className="mt-0.5 text-sm text-muted">
                    Practice:{' '}
                    <a href={pattern.url} target="_blank" rel="noreferrer" className="link">
                      {pattern.practice} ↗
                    </a>
                  </p>
                </li>
              ))}
            </ul>
          </section>

          <section aria-label={`${selected.label} mock questions`} className="card p-5">
            <h2 className="text-sm font-semibold text-ink">Mock questions — {selected.label}</h2>
            <ol className="mt-3 space-y-3">
              {selected.mockQuestions.map((question, i) => (
                <li key={question} className="flex gap-3 text-sm">
                  <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-subtle text-[11px] font-semibold text-ink-soft ring-1 ring-line">
                    {i + 1}
                  </span>
                  <span className="text-ink-soft">{question}</span>
                </li>
              ))}
            </ol>
            <p className="mt-4 text-xs text-muted">
              Answer each one out loud in under two minutes. If you stall, that's the gap to
              practice next.
            </p>
          </section>
        </div>

        <StarBank />
      </main>
    </div>
  )
}
