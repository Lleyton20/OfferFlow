import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { describeApiError, isUnauthorized } from '../api/client'
import {
  deactivateMyMentorProfile,
  getMentorRequests,
  getMyMentorProfile,
  listMentors,
  requestMentor,
  updateMentorRequest,
  upsertMyMentorProfile,
  type MentorProfile,
} from '../api/ecosystem'
import { AppHeader } from '../components/AppHeader'
import { EmptyState } from '../components/EmptyState'
import { PageHeader } from '../components/PageHeader'
import { ListSkeleton } from '../components/Skeleton'
import { useToast } from '../components/useToast'
import { useAuth } from '../context/useAuth'
import { PROGRAMS, type EcosystemTrack } from '../data/ecosystem'
import {
  ALL_TRACKS,
  filterPrograms,
  formatIsoDate,
  parseListInput,
  programIdentities,
  trackLabel,
} from '../lib/hub'

function errorText(err: unknown): string {
  return err instanceof Error ? err.message : 'Something went wrong. Please try again.'
}

function StatusChip({ status }: { status: string }) {
  const tone =
    status === 'accepted' ? 'chip-brand' : status === 'declined' ? 'chip-danger' : 'chip-warning'
  return <span className={`chip ${tone}`}>{status}</span>
}

export function CommunityPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const toast = useToast()

  // --- Programs directory filters (curated local data) ---
  const [programTrack, setProgramTrack] = useState<EcosystemTrack | ''>('')
  const [programIdentity, setProgramIdentity] = useState('')
  const [mentorshipOnly, setMentorshipOnly] = useState(false)
  const identities = useMemo(() => programIdentities(PROGRAMS), [])
  const programs = useMemo(
    () =>
      filterPrograms(PROGRAMS, {
        track: programTrack,
        identity: programIdentity,
        mentorshipOnly,
      }),
    [programTrack, programIdentity, mentorshipOnly],
  )

  // --- Mentor directory ---
  const [mentorTrack, setMentorTrack] = useState<EcosystemTrack | ''>('')
  const [mentorF1, setMentorF1] = useState(false)
  const mentorsQuery = useQuery({
    queryKey: ['mentors', mentorTrack, mentorF1],
    queryFn: () => listMentors({ track: mentorTrack, f1: mentorF1 }),
  })
  const myProfileQuery = useQuery({
    queryKey: ['mentor-me'],
    queryFn: getMyMentorProfile,
  })
  const requestsQuery = useQuery({
    queryKey: ['mentor-requests'],
    queryFn: getMentorRequests,
  })

  const invalidateMentors = () => {
    queryClient.invalidateQueries({ queryKey: ['mentors'] })
    queryClient.invalidateQueries({ queryKey: ['mentor-me'] })
    queryClient.invalidateQueries({ queryKey: ['mentor-requests'] })
  }

  // --- Request a mentor (inline composer, one at a time) ---
  const [requestFor, setRequestFor] = useState<MentorProfile | null>(null)
  const [requestMessage, setRequestMessage] = useState('')
  const requestMutation = useMutation({
    mutationFn: ({ mentorId, message }: { mentorId: number; message: string }) =>
      requestMentor(mentorId, message),
    onSuccess: (request) => {
      invalidateMentors()
      setRequestFor(null)
      setRequestMessage('')
      toast.show(`Request sent to ${request.mentor_display_name}`)
    },
    onError: (err) => toast.show(errorText(err), 'error'),
  })
  const pendingMentorIds = new Set(
    (requestsQuery.data?.sent ?? [])
      .filter((request) => request.status === 'pending')
      .map((request) => request.mentor_profile_id),
  )

  const respondMutation = useMutation({
    mutationFn: ({ id, status }: { id: number; status: 'accepted' | 'declined' }) =>
      updateMentorRequest(id, status),
    onSuccess: (request) => {
      invalidateMentors()
      toast.show(`Request ${request.status}`)
    },
    onError: (err) => toast.show(errorText(err), 'error'),
  })

  // --- Become a mentor form ---
  const [form, setForm] = useState({
    display_name: '',
    school_or_company: '',
    tracks: [] as EcosystemTrack[],
    identities: '',
    f1_experience: false,
    contact_preference: '',
    bio: '',
    is_active: true,
  })
  const myProfile = myProfileQuery.data
  useEffect(() => {
    if (myProfile) {
      setForm({
        display_name: myProfile.display_name,
        school_or_company: myProfile.school_or_company ?? '',
        tracks: myProfile.tracks.filter((t): t is EcosystemTrack =>
          (ALL_TRACKS as string[]).includes(t),
        ),
        identities: myProfile.identities.join(', '),
        f1_experience: myProfile.f1_experience,
        contact_preference: myProfile.contact_preference ?? '',
        bio: myProfile.bio ?? '',
        is_active: myProfile.is_active,
      })
    } else if (myProfile === null) {
      setForm((old) => ({ ...old, display_name: old.display_name || (user?.full_name ?? '') }))
    }
    // Prefill once per loaded profile version; typing shouldn't be overwritten.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [myProfile?.id, myProfile?.updated_at])

  const saveProfileMutation = useMutation({
    mutationFn: upsertMyMentorProfile,
    onSuccess: (profile) => {
      invalidateMentors()
      toast.show(profile.is_active ? 'Your mentor profile is live' : 'Mentor profile saved (hidden)')
    },
    onError: (err) => toast.show(errorText(err), 'error'),
  })
  const deactivateMutation = useMutation({
    mutationFn: deactivateMyMentorProfile,
    onSuccess: () => {
      invalidateMentors()
      toast.show('You are no longer listed as a mentor')
    },
    onError: (err) => toast.show(errorText(err), 'error'),
  })

  function handleSaveProfile(event: FormEvent) {
    event.preventDefault()
    if (!form.display_name.trim()) {
      toast.show('Add a display name so mentees know who you are', 'error')
      return
    }
    if (form.tracks.length === 0) {
      toast.show('Pick at least one track you can mentor in', 'error')
      return
    }
    saveProfileMutation.mutate({
      display_name: form.display_name.trim(),
      school_or_company: form.school_or_company.trim() || null,
      tracks: form.tracks,
      identities: parseListInput(form.identities),
      f1_experience: form.f1_experience,
      contact_preference: form.contact_preference.trim() || null,
      bio: form.bio.trim() || null,
      is_active: form.is_active,
    })
  }

  function toggleTrack(track: EcosystemTrack, checked: boolean) {
    setForm((old) => ({
      ...old,
      tracks: checked ? [...old.tracks, track] : old.tracks.filter((t) => t !== track),
    }))
  }

  const sent = requestsQuery.data?.sent ?? []
  const received = requestsQuery.data?.received ?? []

  return (
    <div className="min-h-screen bg-canvas">
      <AppHeader active="community" />

      <main className="page">
        <PageHeader
          title="Community"
          description="Programs and communities worth joining, plus opt-in mentors from other OfferFlow members. Nothing here is seeded — mentors appear only when they choose to list themselves."
        />

        {/* ---------------- Programs ---------------- */}
        <section aria-labelledby="programs-heading" className="mb-10">
          <h2 id="programs-heading" className="text-lg font-semibold tracking-tight text-ink">
            Programs &amp; communities
          </h2>
          <p className="mt-1 text-sm text-muted">
            {programs.length} of {PROGRAMS.length} programs shown. Dates and eligibility change
            every cycle — verify at the source before you plan around one.
          </p>

          <div className="card mt-4 grid gap-3 p-4 sm:grid-cols-3">
            <div className="field">
              <label htmlFor="program-track" className="label">
                Track
              </label>
              <select
                id="program-track"
                className="input"
                value={programTrack}
                onChange={(event) => setProgramTrack(event.target.value as EcosystemTrack | '')}
              >
                <option value="">All tracks</option>
                {ALL_TRACKS.map((track) => (
                  <option key={track} value={track}>
                    {trackLabel(track)}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="program-identity" className="label">
                Community
              </label>
              <select
                id="program-identity"
                className="input"
                value={programIdentity}
                onChange={(event) => setProgramIdentity(event.target.value)}
              >
                <option value="">All communities</option>
                {identities.map((identity) => (
                  <option key={identity} value={identity}>
                    {identity}
                  </option>
                ))}
              </select>
            </div>
            <label className="flex items-center gap-2 self-end pb-2 text-sm text-ink-soft">
              <input
                type="checkbox"
                checked={mentorshipOnly}
                onChange={(event) => setMentorshipOnly(event.target.checked)}
                className="h-4 w-4 accent-brand-600"
              />
              Mentorship programs only
            </label>
          </div>

          {programs.length === 0 ? (
            <div className="mt-4">
              <EmptyState
                title="No programs match those filters"
                description="Try a different track or community — or clear the mentorship filter."
              />
            </div>
          ) : (
            <ul className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {programs.map((program) => (
                <li key={program.id} className="card card-interactive flex flex-col p-5">
                  <div className="flex items-start justify-between gap-2">
                    <h3 className="text-sm font-semibold text-ink">{program.name}</h3>
                    {program.mentorship && <span className="chip chip-brand shrink-0">Mentorship</span>}
                  </div>
                  <p className="mt-2 flex-1 text-sm text-ink-soft">{program.whatItOffers}</p>
                  <p className="mt-2 text-xs text-muted">
                    <span className="font-medium text-ink-soft">Who it's for:</span> {program.whoFor}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {program.tracks.map((track) => (
                      <span key={track} className="chip chip-neutral">
                        {trackLabel(track)}
                      </span>
                    ))}
                    {program.identities.map((identity) => (
                      <span key={identity} className="chip chip-neutral">
                        {identity}
                      </span>
                    ))}
                  </div>
                  <p className="mt-3 text-xs text-muted">{program.deadlineNote}</p>
                  <a
                    href={program.url}
                    target="_blank"
                    rel="noreferrer"
                    className="link mt-3 text-sm"
                    aria-label={`Visit ${program.name} (opens in a new tab)`}
                  >
                    Visit program <span aria-hidden="true">↗</span>
                  </a>
                </li>
              ))}
            </ul>
          )}
        </section>

        {/* ---------------- Mentors ---------------- */}
        <section aria-labelledby="mentors-heading" className="mb-10">
          <h2 id="mentors-heading" className="text-lg font-semibold tracking-tight text-ink">
            Mentors
          </h2>
          <p className="mt-1 max-w-2xl text-sm text-muted">
            Members who opted in to mentor. Your email is never shown — a mentor only sees your
            name and the message you send, and you only see the contact preference they wrote
            themselves.
          </p>

          <div className="card mt-4 grid gap-3 p-4 sm:grid-cols-2">
            <div className="field">
              <label htmlFor="mentor-track" className="label">
                Mentor track
              </label>
              <select
                id="mentor-track"
                className="input"
                value={mentorTrack}
                onChange={(event) => setMentorTrack(event.target.value as EcosystemTrack | '')}
              >
                <option value="">All tracks</option>
                {ALL_TRACKS.map((track) => (
                  <option key={track} value={track}>
                    {trackLabel(track)}
                  </option>
                ))}
              </select>
            </div>
            <label className="flex items-center gap-2 self-end pb-2 text-sm text-ink-soft">
              <input
                type="checkbox"
                checked={mentorF1}
                onChange={(event) => setMentorF1(event.target.checked)}
                className="h-4 w-4 accent-brand-600"
              />
              Has F-1 / international student experience
            </label>
          </div>

          {mentorsQuery.isLoading && (
            <div className="mt-4">
              <ListSkeleton rows={2} />
            </div>
          )}
          {mentorsQuery.isError && !isUnauthorized(mentorsQuery.error) && (
            <div
              role="alert"
              className="mt-4 rounded-lg border border-danger/20 bg-danger-soft px-4 py-3 text-sm text-danger"
            >
              {describeApiError(mentorsQuery.error)}
            </div>
          )}
          {mentorsQuery.data && mentorsQuery.data.mentors.length === 0 && (
            <div className="mt-4">
              <EmptyState
                title="No mentors listed yet"
                description="The directory only shows members who created a mentor profile — nobody has opted in under these filters yet. The programs above (CodePath, ADPList, ColorStack…) are a good place to find a mentor meanwhile, or list yourself below."
              />
            </div>
          )}
          {mentorsQuery.data && mentorsQuery.data.mentors.length > 0 && (
            <ul className="mt-4 grid gap-3 sm:grid-cols-2">
              {mentorsQuery.data.mentors.map((mentor) => (
                <li key={mentor.id} className="card flex flex-col p-5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <h3 className="truncate text-sm font-semibold text-ink">
                        {mentor.display_name}
                      </h3>
                      {mentor.school_or_company && (
                        <p className="text-xs text-muted">{mentor.school_or_company}</p>
                      )}
                    </div>
                    {mentor.is_me && <span className="chip chip-brand shrink-0">You</span>}
                  </div>
                  {mentor.bio && <p className="mt-2 flex-1 text-sm text-ink-soft">{mentor.bio}</p>}
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {mentor.tracks.map((track) => (
                      <span key={track} className="chip chip-neutral">
                        {trackLabel(track)}
                      </span>
                    ))}
                    {mentor.identities.map((identity) => (
                      <span key={identity} className="chip chip-neutral">
                        {identity}
                      </span>
                    ))}
                    {mentor.f1_experience && <span className="chip chip-brand">F-1 experience</span>}
                  </div>
                  {mentor.contact_preference && (
                    <p className="mt-3 text-xs text-muted">
                      <span className="font-medium text-ink-soft">Preferred contact:</span>{' '}
                      {mentor.contact_preference}
                    </p>
                  )}

                  {!mentor.is_me &&
                    (requestFor?.id === mentor.id ? (
                      <form
                        className="mt-4 space-y-2"
                        onSubmit={(event) => {
                          event.preventDefault()
                          if (!requestMessage.trim()) {
                            toast.show('Write a short message first', 'error')
                            return
                          }
                          requestMutation.mutate({
                            mentorId: mentor.id,
                            message: requestMessage.trim(),
                          })
                        }}
                      >
                        <div className="field">
                          <label htmlFor={`mentor-request-${mentor.id}`} className="label">
                            Message to {mentor.display_name}
                          </label>
                          <textarea
                            id={`mentor-request-${mentor.id}`}
                            className="input"
                            rows={3}
                            maxLength={2000}
                            value={requestMessage}
                            onChange={(event) => setRequestMessage(event.target.value)}
                            placeholder="Hi! I'm preparing for SWE internships and would love 20 minutes to ask about…"
                          />
                          <p className="hint">
                            They'll see your name and this message — not your email.
                          </p>
                        </div>
                        <div className="flex gap-2">
                          <button
                            type="submit"
                            className="btn btn-primary btn-sm"
                            disabled={requestMutation.isPending}
                          >
                            {requestMutation.isPending ? 'Sending…' : 'Send request'}
                          </button>
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            onClick={() => setRequestFor(null)}
                          >
                            Cancel
                          </button>
                        </div>
                      </form>
                    ) : pendingMentorIds.has(mentor.id) ? (
                      <p className="mt-4">
                        <span className="chip chip-warning">Request pending</span>
                      </p>
                    ) : (
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm mt-4 self-start"
                        onClick={() => {
                          setRequestFor(mentor)
                          setRequestMessage('')
                        }}
                      >
                        Request mentorship
                      </button>
                    ))}
                </li>
              ))}
            </ul>
          )}
        </section>

        {/* ---------------- My requests ---------------- */}
        <section aria-labelledby="requests-heading" className="mb-10">
          <h2 id="requests-heading" className="text-lg font-semibold tracking-tight text-ink">
            My mentor requests
          </h2>
          {requestsQuery.isLoading && (
            <div className="mt-4">
              <ListSkeleton rows={1} />
            </div>
          )}
          {requestsQuery.isError && !isUnauthorized(requestsQuery.error) && (
            <div
              role="alert"
              className="mt-4 rounded-lg border border-danger/20 bg-danger-soft px-4 py-3 text-sm text-danger"
            >
              {describeApiError(requestsQuery.error)}
            </div>
          )}
          {requestsQuery.data && sent.length === 0 && received.length === 0 && (
            <div className="mt-4">
              <EmptyState
                title="No requests yet"
                description="Requests you send to mentors, and requests mentees send you, will show up here."
              />
            </div>
          )}
          <div className="mt-4 grid gap-3 lg:grid-cols-2">
            {sent.length > 0 && (
              <div className="card p-5">
                <h3 className="text-sm font-semibold text-ink">Sent</h3>
                <ul className="mt-3 space-y-3">
                  {sent.map((request) => (
                    <li key={request.id} className="border-b border-line pb-3 last:border-0 last:pb-0">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-sm font-medium text-ink">
                          {request.mentor_display_name}
                        </span>
                        <StatusChip status={request.status} />
                      </div>
                      <p className="mt-1 text-sm text-ink-soft">{request.message}</p>
                      <p className="mt-1 text-xs text-muted">{formatIsoDate(request.created_at)}</p>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {received.length > 0 && (
              <div className="card p-5">
                <h3 className="text-sm font-semibold text-ink">Received</h3>
                <ul className="mt-3 space-y-3">
                  {received.map((request) => (
                    <li key={request.id} className="border-b border-line pb-3 last:border-0 last:pb-0">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-sm font-medium text-ink">{request.requester_name}</span>
                        <StatusChip status={request.status} />
                      </div>
                      <p className="mt-1 text-sm text-ink-soft">{request.message}</p>
                      <p className="mt-1 text-xs text-muted">{formatIsoDate(request.created_at)}</p>
                      {request.status === 'pending' && (
                        <div className="mt-2 flex gap-2">
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            disabled={respondMutation.isPending}
                            onClick={() =>
                              respondMutation.mutate({ id: request.id, status: 'accepted' })
                            }
                          >
                            Accept
                          </button>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            disabled={respondMutation.isPending}
                            onClick={() =>
                              respondMutation.mutate({ id: request.id, status: 'declined' })
                            }
                          >
                            Decline
                          </button>
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </section>

        {/* ---------------- Become a mentor ---------------- */}
        <section aria-labelledby="become-mentor-heading" className="card p-5 sm:p-6">
          <h2 id="become-mentor-heading" className="text-lg font-semibold tracking-tight text-ink">
            {myProfile ? 'Your mentor profile' : 'Become a mentor'}
          </h2>
          <p className="mt-1 max-w-2xl text-sm text-muted">
            List yourself so other students can request mentorship. Only what you write here is
            shown — never your account email. You can hide or remove your listing any time;
            deactivating keeps your past requests.
          </p>
          {myProfile && !myProfile.is_active && (
            <p className="mt-3">
              <span className="chip chip-warning">Currently hidden from the directory</span>
            </p>
          )}

          <form onSubmit={handleSaveProfile} className="mt-5 grid gap-4 sm:grid-cols-2">
            <div className="field">
              <label htmlFor="mentor-display-name" className="label">
                Display name *
              </label>
              <input
                id="mentor-display-name"
                className="input"
                required
                maxLength={120}
                value={form.display_name}
                onChange={(event) => setForm({ ...form, display_name: event.target.value })}
              />
            </div>
            <div className="field">
              <label htmlFor="mentor-school-company" className="label">
                School or company
              </label>
              <input
                id="mentor-school-company"
                className="input"
                maxLength={200}
                value={form.school_or_company}
                onChange={(event) => setForm({ ...form, school_or_company: event.target.value })}
                placeholder="e.g. Grambling State University"
              />
            </div>

            <fieldset className="field sm:col-span-2">
              <legend className="label">Tracks you can mentor in *</legend>
              <div className="flex flex-wrap gap-x-4 gap-y-2 pt-1">
                {ALL_TRACKS.map((track) => (
                  <label key={track} className="flex items-center gap-2 text-sm text-ink-soft">
                    <input
                      type="checkbox"
                      checked={form.tracks.includes(track)}
                      onChange={(event) => toggleTrack(track, event.target.checked)}
                      className="h-4 w-4 accent-brand-600"
                    />
                    {trackLabel(track)}
                  </label>
                ))}
              </div>
            </fieldset>

            <div className="field">
              <label htmlFor="mentor-identities" className="label">
                Communities (comma-separated)
              </label>
              <input
                id="mentor-identities"
                className="input"
                value={form.identities}
                onChange={(event) => setForm({ ...form, identities: event.target.value })}
                placeholder="e.g. Black, First-generation, International students"
              />
            </div>
            <div className="field">
              <label htmlFor="mentor-contact" className="label">
                Preferred contact
              </label>
              <input
                id="mentor-contact"
                className="input"
                maxLength={300}
                value={form.contact_preference}
                onChange={(event) => setForm({ ...form, contact_preference: event.target.value })}
                placeholder="e.g. Message me on LinkedIn after I accept"
              />
              <p className="hint">Shown publicly on your listing — write only what you're happy to share.</p>
            </div>

            <div className="field sm:col-span-2">
              <label htmlFor="mentor-bio" className="label">
                Bio
              </label>
              <textarea
                id="mentor-bio"
                className="input"
                rows={3}
                maxLength={1000}
                value={form.bio}
                onChange={(event) => setForm({ ...form, bio: event.target.value })}
                placeholder="What have you done, and what can you help with? Internships, CPT paperwork, interview prep…"
              />
            </div>

            <label className="flex items-center gap-2 text-sm text-ink-soft">
              <input
                type="checkbox"
                checked={form.f1_experience}
                onChange={(event) => setForm({ ...form, f1_experience: event.target.checked })}
                className="h-4 w-4 accent-brand-600"
              />
              I have F-1 / international student experience
            </label>
            <label className="flex items-center gap-2 text-sm text-ink-soft">
              <input
                type="checkbox"
                checked={form.is_active}
                onChange={(event) => setForm({ ...form, is_active: event.target.checked })}
                className="h-4 w-4 accent-brand-600"
              />
              Show me in the mentor directory
            </label>

            <div className="flex flex-wrap gap-2 sm:col-span-2">
              <button
                type="submit"
                className="btn btn-primary"
                disabled={saveProfileMutation.isPending || myProfileQuery.isLoading}
              >
                {saveProfileMutation.isPending
                  ? 'Saving…'
                  : myProfile
                    ? 'Save mentor profile'
                    : 'List me as a mentor'}
              </button>
              {myProfile?.is_active && (
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={deactivateMutation.isPending}
                  onClick={() => {
                    if (confirm('Hide your mentor profile from the directory?')) {
                      deactivateMutation.mutate()
                    }
                  }}
                >
                  Hide my listing
                </button>
              )}
            </div>
          </form>
        </section>
      </main>
    </div>
  )
}
