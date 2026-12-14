import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState, type FormEvent } from 'react'
import { describeApiError, isUnauthorized } from '../api/client'
import {
  blockConnection,
  createCohortPost,
  createConnection,
  createListing,
  deactivateMyRoommateProfile,
  deleteListing,
  getCohort,
  getMyRoommateProfile,
  getRoommateMatches,
  listConnections,
  listListings,
  myListings,
  respondToConnection,
  updateListing,
  upsertMyRoommateProfile,
  type ConnectionKind,
  type GenderPreference,
  type GuestsPreference,
  type Listing,
  type ListingFilters,
  type ListingType,
  type SleepSchedule,
} from '../api/housing'
import { AppHeader } from '../components/AppHeader'
import { EmptyState } from '../components/EmptyState'
import { PageHeader } from '../components/PageHeader'
import { ListSkeleton } from '../components/Skeleton'
import { useToast } from '../components/useToast'
import { CITY_GUIDES, SCAM_SAFETY_CHECKLIST } from '../data/housing'
import {
  BREAKDOWN_MAX,
  breakdownLabel,
  centsToDollarsInput,
  dollarsToCents,
  formatIsoDate,
  formatMoneyCents,
  parseListInput,
  seasonForDate,
} from '../lib/hub'

type Tab = 'listings' | 'roommates' | 'cohorts' | 'guides'

const TABS: { key: Tab; label: string }[] = [
  { key: 'listings', label: 'Listings' },
  { key: 'roommates', label: 'Roommates' },
  { key: 'cohorts', label: 'Cohorts' },
  { key: 'guides', label: 'City guides' },
]

const LISTING_TYPE_LABELS: Record<ListingType, string> = {
  sublet: 'Sublet',
  room: 'Room',
  apartment: 'Apartment',
}

function errorText(err: unknown): string {
  return err instanceof Error ? err.message : 'Something went wrong. Please try again.'
}

function prettify(value: string | null | undefined): string {
  if (!value) return ''
  return value.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase())
}

function ErrorBanner({ error }: { error: unknown }) {
  if (!error || isUnauthorized(error)) return null
  return (
    <div
      role="alert"
      className="mb-4 rounded-lg border border-danger/20 bg-danger-soft px-4 py-3 text-sm text-danger"
    >
      {describeApiError(error)}
    </div>
  )
}

function ScamChecklist() {
  const [checked, setChecked] = useState<boolean[]>(() => SCAM_SAFETY_CHECKLIST.map(() => false))
  return (
    <section aria-labelledby="scam-checklist-heading" className="card p-5">
      <h3 id="scam-checklist-heading" className="text-sm font-semibold text-ink">
        Scam-safety checklist
      </h3>
      <p className="mt-1 text-xs text-muted">
        Run through this before you pay anyone anything. Listings here show city and neighborhood
        only — never share an exact address, passport, or SEVIS details to “hold” a room.
      </p>
      <ul className="mt-3 space-y-2">
        {SCAM_SAFETY_CHECKLIST.map((item, index) => (
          <li key={item}>
            <label className="flex items-start gap-2 text-sm text-ink-soft">
              <input
                type="checkbox"
                checked={checked[index]}
                onChange={(event) =>
                  setChecked((old) => old.map((v, i) => (i === index ? event.target.checked : v)))
                }
                className="mt-0.5 h-4 w-4 shrink-0 accent-brand-600"
              />
              <span className={checked[index] ? 'text-muted line-through' : undefined}>{item}</span>
            </label>
          </li>
        ))}
      </ul>
    </section>
  )
}

interface ConnectTarget {
  key: string
  userId: number
  name: string
  kind: ConnectionKind
}

export function HousingPage() {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [tab, setTab] = useState<Tab>('listings')

  const invalidateHousing = () => {
    queryClient.invalidateQueries({ queryKey: ['housing-listings'] })
    queryClient.invalidateQueries({ queryKey: ['housing-my-listings'] })
    queryClient.invalidateQueries({ queryKey: ['roommate-me'] })
    queryClient.invalidateQueries({ queryKey: ['roommate-matches'] })
    queryClient.invalidateQueries({ queryKey: ['housing-connections'] })
    queryClient.invalidateQueries({ queryKey: ['cohort'] })
  }

  // ---------------- Connections (shared by listings / matches / cohorts) ----------------
  const connectionsQuery = useQuery({
    queryKey: ['housing-connections'],
    queryFn: listConnections,
  })
  const allConnections = [
    ...(connectionsQuery.data?.sent ?? []),
    ...(connectionsQuery.data?.received ?? []),
  ]
  function connectionState(userId: number, kind: ConnectionKind): string | null {
    const row = allConnections.find((c) => c.other_user_id === userId && c.kind === kind)
    return row && (row.status === 'pending' || row.status === 'accepted') ? row.status : null
  }

  const [connectTarget, setConnectTarget] = useState<ConnectTarget | null>(null)
  const [connectMessage, setConnectMessage] = useState('')
  const connectMutation = useMutation({
    mutationFn: createConnection,
    onSuccess: (connection) => {
      invalidateHousing()
      setConnectTarget(null)
      setConnectMessage('')
      toast.show(`Connection request sent to ${connection.other_name}`)
    },
    onError: (err) => toast.show(errorText(err), 'error'),
  })
  const respondMutation = useMutation({
    mutationFn: ({ id, status }: { id: number; status: 'accepted' | 'declined' }) =>
      respondToConnection(id, status),
    onSuccess: (connection) => {
      invalidateHousing()
      toast.show(
        connection.status === 'accepted'
          ? `Connected with ${connection.other_name} — contact details are now visible`
          : 'Request declined',
      )
    },
    onError: (err) => toast.show(errorText(err), 'error'),
  })
  const blockMutation = useMutation({
    mutationFn: blockConnection,
    onSuccess: () => {
      invalidateHousing()
      toast.show('User blocked — you will no longer see each other here')
    },
    onError: (err) => toast.show(errorText(err), 'error'),
  })

  /** Connect button, pending/accepted chip, or inline message composer for one person. */
  function connectControl(target: ConnectTarget, label = 'Request connection') {
    const state = connectionState(target.userId, target.kind)
    if (state === 'accepted') return <span className="chip chip-brand">Connected</span>
    if (state === 'pending') return <span className="chip chip-warning">Request pending</span>
    if (connectTarget?.key === target.key) {
      return (
        <form
          className="w-full space-y-2"
          onSubmit={(event) => {
            event.preventDefault()
            connectMutation.mutate({
              recipient_id: target.userId,
              kind: target.kind,
              message: connectMessage.trim(),
            })
          }}
        >
          <div className="field">
            <label htmlFor={`connect-${target.key}`} className="label">
              Message to {target.name}
            </label>
            <textarea
              id={`connect-${target.key}`}
              className="input"
              rows={2}
              maxLength={2000}
              value={connectMessage}
              onChange={(event) => setConnectMessage(event.target.value)}
              placeholder="Hi! I'll be interning nearby this summer and…"
            />
            <p className="hint">
              If they accept, you'll both see each other's contact preference. Your email is never
              shared.
            </p>
          </div>
          <div className="flex gap-2">
            <button
              type="submit"
              className="btn btn-primary btn-sm"
              disabled={connectMutation.isPending}
            >
              {connectMutation.isPending ? 'Sending…' : 'Send request'}
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => setConnectTarget(null)}
            >
              Cancel
            </button>
          </div>
        </form>
      )
    }
    return (
      <button
        type="button"
        className="btn btn-secondary btn-sm"
        onClick={() => {
          setConnectTarget(target)
          setConnectMessage('')
        }}
      >
        {label}
      </button>
    )
  }

  // ---------------- Listings ----------------
  const [filterDraft, setFilterDraft] = useState({
    city: '',
    listing_type: '' as ListingType | '',
    furnished: '' as '' | 'true' | 'false',
    max_price: '',
    available_from: '',
    available_to: '',
  })
  const [appliedFilters, setAppliedFilters] = useState<ListingFilters>({})
  const listingsQuery = useQuery({
    queryKey: ['housing-listings', appliedFilters],
    queryFn: () => listListings(appliedFilters),
  })
  const myListingsQuery = useQuery({
    queryKey: ['housing-my-listings'],
    queryFn: myListings,
  })

  const emptyListingForm = {
    city: '',
    neighborhood: '',
    listing_type: 'room' as ListingType,
    price: '',
    available_from: '',
    available_to: '',
    furnished: false,
    transit_notes: '',
    photo_url: '',
    contact_preference: '',
    contact_public: false,
    description: '',
    is_active: true,
  }
  const [listingForm, setListingForm] = useState(emptyListingForm)
  const [showListingForm, setShowListingForm] = useState(false)
  const [editingListingId, setEditingListingId] = useState<number | null>(null)

  const saveListingMutation = useMutation({
    mutationFn: (data: Parameters<typeof createListing>[0]) =>
      editingListingId ? updateListing(editingListingId, data) : createListing(data),
    onSuccess: () => {
      invalidateHousing()
      setShowListingForm(false)
      setEditingListingId(null)
      setListingForm(emptyListingForm)
      toast.show(editingListingId ? 'Listing updated' : 'Listing posted')
    },
    onError: (err) => toast.show(errorText(err), 'error'),
  })
  const deleteListingMutation = useMutation({
    mutationFn: deleteListing,
    onSuccess: () => {
      invalidateHousing()
      toast.show('Listing deleted')
    },
    onError: (err) => toast.show(errorText(err), 'error'),
  })
  const toggleListingMutation = useMutation({
    mutationFn: ({ id, is_active }: { id: number; is_active: boolean }) =>
      updateListing(id, { is_active }),
    onSuccess: (listing) => {
      invalidateHousing()
      toast.show(listing.is_active ? 'Listing is live again' : 'Listing hidden')
    },
    onError: (err) => toast.show(errorText(err), 'error'),
  })

  function startEditListing(listing: Listing) {
    setEditingListingId(listing.id)
    setListingForm({
      city: listing.city,
      neighborhood: listing.neighborhood ?? '',
      listing_type: listing.listing_type,
      price: centsToDollarsInput(listing.price_cents),
      available_from: listing.available_from,
      available_to: listing.available_to ?? '',
      furnished: listing.furnished,
      transit_notes: listing.transit_notes ?? '',
      photo_url: listing.photo_url ?? '',
      contact_preference: listing.contact_preference ?? '',
      contact_public: listing.contact_public,
      description: listing.description ?? '',
      is_active: listing.is_active,
    })
    setShowListingForm(true)
  }

  function handleSaveListing(event: FormEvent) {
    event.preventDefault()
    const priceCents = dollarsToCents(listingForm.price)
    if (!listingForm.city.trim()) return toast.show('Add the city', 'error')
    if (!priceCents) return toast.show('Add a monthly price above $0', 'error')
    if (!listingForm.available_from) return toast.show('Add an available-from date', 'error')
    if (listingForm.available_to && listingForm.available_to < listingForm.available_from) {
      return toast.show('Available-to must be on or after available-from', 'error')
    }
    if (
      listingForm.photo_url.trim() &&
      !/^https?:\/\//.test(listingForm.photo_url.trim())
    ) {
      return toast.show('Photo URL must start with http:// or https://', 'error')
    }
    saveListingMutation.mutate({
      city: listingForm.city.trim(),
      neighborhood: listingForm.neighborhood.trim() || null,
      listing_type: listingForm.listing_type,
      price_cents: priceCents,
      available_from: listingForm.available_from,
      available_to: listingForm.available_to || null,
      furnished: listingForm.furnished,
      transit_notes: listingForm.transit_notes.trim() || null,
      photo_url: listingForm.photo_url.trim() || null,
      contact_preference: listingForm.contact_preference.trim() || null,
      contact_public: listingForm.contact_public,
      description: listingForm.description.trim() || null,
      is_active: listingForm.is_active,
    })
  }

  function applyFilters(event: FormEvent) {
    event.preventDefault()
    if (
      filterDraft.available_from &&
      filterDraft.available_to &&
      filterDraft.available_to < filterDraft.available_from
    ) {
      toast.show('The end of your window must be on or after the start', 'error')
      return
    }
    setAppliedFilters({
      city: filterDraft.city.trim() || undefined,
      listing_type: filterDraft.listing_type || undefined,
      furnished: filterDraft.furnished === '' ? undefined : filterDraft.furnished === 'true',
      max_price_cents: dollarsToCents(filterDraft.max_price) ?? undefined,
      available_from: filterDraft.available_from || undefined,
      available_to: filterDraft.available_to || undefined,
    })
  }

  // ---------------- Roommate profile + matches ----------------
  const myProfileQuery = useQuery({
    queryKey: ['roommate-me'],
    queryFn: getMyRoommateProfile,
  })
  const myProfile = myProfileQuery.data
  const matchesQuery = useQuery({
    queryKey: ['roommate-matches'],
    queryFn: getRoommateMatches,
    enabled: Boolean(myProfile?.is_active),
  })

  const [profileForm, setProfileForm] = useState({
    display_name: '',
    city: '',
    company: '',
    school: '',
    start_date: '',
    end_date: '',
    budget: '',
    sleep_schedule: '' as '' | SleepSchedule,
    cleanliness: '',
    guests_preference: '' as '' | GuestsPreference,
    gender_preference: 'any' as GenderPreference,
    languages: '',
    bio: '',
    contact_preference: '',
    cohort_visible: false,
    is_active: true,
  })
  useEffect(() => {
    if (!myProfile) return
    setProfileForm({
      display_name: myProfile.display_name ?? '',
      city: myProfile.city,
      company: myProfile.company ?? '',
      school: myProfile.school ?? '',
      start_date: myProfile.start_date,
      end_date: myProfile.end_date,
      budget: centsToDollarsInput(myProfile.budget_max_cents),
      sleep_schedule: myProfile.sleep_schedule ?? '',
      cleanliness: myProfile.cleanliness ? String(myProfile.cleanliness) : '',
      guests_preference: myProfile.guests_preference ?? '',
      gender_preference: myProfile.gender_preference,
      languages: myProfile.languages.join(', '),
      bio: myProfile.bio ?? '',
      contact_preference: myProfile.contact_preference ?? '',
      cohort_visible: myProfile.cohort_visible,
      is_active: myProfile.is_active,
    })
    // Prefill once per loaded profile version; typing shouldn't be overwritten.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [myProfile?.id, myProfile?.updated_at])

  const saveProfileMutation = useMutation({
    mutationFn: upsertMyRoommateProfile,
    onSuccess: () => {
      invalidateHousing()
      toast.show('Roommate profile saved — matches updated')
    },
    onError: (err) => toast.show(errorText(err), 'error'),
  })
  const deactivateProfileMutation = useMutation({
    mutationFn: deactivateMyRoommateProfile,
    onSuccess: () => {
      invalidateHousing()
      toast.show('Profile hidden from matches and cohorts')
    },
    onError: (err) => toast.show(errorText(err), 'error'),
  })

  function handleSaveProfile(event: FormEvent) {
    event.preventDefault()
    if (!profileForm.city.trim()) return toast.show('Add the city you will be in', 'error')
    if (!profileForm.start_date || !profileForm.end_date) {
      return toast.show('Add your start and end dates', 'error')
    }
    if (profileForm.end_date < profileForm.start_date) {
      return toast.show('End date must be on or after start date', 'error')
    }
    saveProfileMutation.mutate({
      display_name: profileForm.display_name.trim() || null,
      city: profileForm.city.trim(),
      company: profileForm.company.trim() || null,
      school: profileForm.school.trim() || null,
      start_date: profileForm.start_date,
      end_date: profileForm.end_date,
      budget_max_cents: dollarsToCents(profileForm.budget),
      sleep_schedule: profileForm.sleep_schedule || null,
      cleanliness: profileForm.cleanliness ? Number(profileForm.cleanliness) : null,
      guests_preference: profileForm.guests_preference || null,
      gender_preference: profileForm.gender_preference,
      languages: parseListInput(profileForm.languages),
      bio: profileForm.bio.trim() || null,
      contact_preference: profileForm.contact_preference.trim() || null,
      cohort_visible: profileForm.cohort_visible,
      is_active: profileForm.is_active,
    })
  }

  // ---------------- Cohorts ----------------
  const [cohortCity, setCohortCity] = useState('')
  const [cohortSeason, setCohortSeason] = useState('')
  const [appliedCohort, setAppliedCohort] = useState<{ city: string; season: string } | null>(null)
  useEffect(() => {
    if (!myProfile || appliedCohort) return
    const season = seasonForDate(myProfile.start_date)
    if (!season) return
    setCohortCity(myProfile.city)
    setCohortSeason(season)
    setAppliedCohort({ city: myProfile.city, season })
    // Default to the caller's own cohort once their profile loads.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [myProfile?.id])

  const cohortQuery = useQuery({
    queryKey: ['cohort', appliedCohort?.city, appliedCohort?.season],
    queryFn: () => getCohort(appliedCohort!.city, appliedCohort!.season),
    enabled: Boolean(appliedCohort),
  })
  const [postForm, setPostForm] = useState({ title: '', body: '', event_date: '' })
  const postMutation = useMutation({
    mutationFn: () =>
      createCohortPost(appliedCohort!.city, appliedCohort!.season, {
        title: postForm.title.trim(),
        body: postForm.body.trim(),
        event_date: postForm.event_date || null,
      }),
    onSuccess: () => {
      invalidateHousing()
      setPostForm({ title: '', body: '', event_date: '' })
      toast.show('Posted to your cohort')
    },
    onError: (err) => toast.show(errorText(err), 'error'),
  })

  const listings = listingsQuery.data?.listings ?? []
  const myListingRows = myListingsQuery.data?.listings ?? []
  const matches = matchesQuery.data?.matches ?? []
  const sentConnections = connectionsQuery.data?.sent ?? []
  const receivedConnections = connectionsQuery.data?.received ?? []

  return (
    <div className="min-h-screen bg-canvas">
      <AppHeader active="housing" />

      <main className="page">
        <PageHeader
          title="Housing & roommates"
          description="Find a summer sublet, roommates in your intern city, and the cohort arriving when you do. Contact details stay hidden until both sides accept a connection — and nothing here is seeded, so empty means nobody has posted yet."
        />

        <div
          role="tablist"
          aria-label="Housing sections"
          className="-mx-4 mb-6 flex gap-2 overflow-x-auto px-4 pb-1 sm:mx-0 sm:px-0"
        >
          {TABS.map((item) => (
            <button
              key={item.key}
              type="button"
              role="tab"
              aria-selected={tab === item.key}
              onClick={() => setTab(item.key)}
              className={`btn shrink-0 ${tab === item.key ? 'btn-primary' : 'btn-secondary'}`}
            >
              {item.label}
            </button>
          ))}
        </div>

        {tab === 'listings' && (
          <div role="tabpanel" aria-label="Listings">
            <form onSubmit={applyFilters} className="card mb-4 grid gap-3 p-4 sm:grid-cols-3 lg:grid-cols-6">
              <div className="field">
                <label htmlFor="filter-city" className="label">City</label>
                <input id="filter-city" className="input" value={filterDraft.city}
                  onChange={(e) => setFilterDraft({ ...filterDraft, city: e.target.value })}
                  placeholder="e.g. Seattle" />
              </div>
              <div className="field">
                <label htmlFor="filter-type" className="label">Type</label>
                <select id="filter-type" className="input" value={filterDraft.listing_type}
                  onChange={(e) => setFilterDraft({ ...filterDraft, listing_type: e.target.value as ListingType | '' })}>
                  <option value="">Any type</option>
                  <option value="sublet">Sublet</option>
                  <option value="room">Room</option>
                  <option value="apartment">Apartment</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="filter-furnished" className="label">Furnished</label>
                <select id="filter-furnished" className="input" value={filterDraft.furnished}
                  onChange={(e) => setFilterDraft({ ...filterDraft, furnished: e.target.value as '' | 'true' | 'false' })}>
                  <option value="">Either</option>
                  <option value="true">Furnished</option>
                  <option value="false">Unfurnished</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="filter-max-price" className="label">Max $/month</label>
                <input id="filter-max-price" className="input" inputMode="decimal" value={filterDraft.max_price}
                  onChange={(e) => setFilterDraft({ ...filterDraft, max_price: e.target.value })}
                  placeholder="1500" />
              </div>
              <div className="field">
                <label htmlFor="filter-from" className="label">Need it from</label>
                <input id="filter-from" type="date" className="input" value={filterDraft.available_from}
                  onChange={(e) => setFilterDraft({ ...filterDraft, available_from: e.target.value })} />
              </div>
              <div className="field">
                <label htmlFor="filter-to" className="label">Need it until</label>
                <input id="filter-to" type="date" className="input" value={filterDraft.available_to}
                  onChange={(e) => setFilterDraft({ ...filterDraft, available_to: e.target.value })} />
              </div>
              <div className="flex flex-wrap gap-2 sm:col-span-3 lg:col-span-6">
                <button type="submit" className="btn btn-primary btn-sm">Apply filters</button>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => {
                  setFilterDraft({ city: '', listing_type: '', furnished: '', max_price: '', available_from: '', available_to: '' })
                  setAppliedFilters({})
                }}>Clear</button>
                <button type="button" className="btn btn-secondary btn-sm sm:ml-auto"
                  aria-expanded={showListingForm}
                  onClick={() => { setShowListingForm(!showListingForm); setEditingListingId(null); setListingForm(emptyListingForm) }}>
                  {showListingForm ? 'Close form' : '+ Post a listing'}
                </button>
              </div>
            </form>

            {showListingForm && (
              <form onSubmit={handleSaveListing} className="card mb-4 grid gap-4 p-5 sm:grid-cols-2" aria-label={editingListingId ? 'Edit listing' : 'Post a listing'}>
                <div className="sm:col-span-2">
                  <h3 className="text-sm font-semibold text-ink">{editingListingId ? 'Edit your listing' : 'Post a listing'}</h3>
                  <p className="mt-1 text-xs text-muted">City and neighborhood only — there is no address field by design. Share the exact address after you accept a connection.</p>
                </div>
                <div className="field">
                  <label htmlFor="listing-city" className="label">City *</label>
                  <input id="listing-city" className="input" required maxLength={120} value={listingForm.city}
                    onChange={(e) => setListingForm({ ...listingForm, city: e.target.value })} />
                </div>
                <div className="field">
                  <label htmlFor="listing-neighborhood" className="label">Neighborhood</label>
                  <input id="listing-neighborhood" className="input" maxLength={120} value={listingForm.neighborhood}
                    onChange={(e) => setListingForm({ ...listingForm, neighborhood: e.target.value })} />
                </div>
                <div className="field">
                  <label htmlFor="listing-type" className="label">Type *</label>
                  <select id="listing-type" className="input" value={listingForm.listing_type}
                    onChange={(e) => setListingForm({ ...listingForm, listing_type: e.target.value as ListingType })}>
                    <option value="sublet">Sublet</option>
                    <option value="room">Room</option>
                    <option value="apartment">Apartment</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="listing-price" className="label">Price $/month *</label>
                  <input id="listing-price" className="input" required inputMode="decimal" value={listingForm.price}
                    onChange={(e) => setListingForm({ ...listingForm, price: e.target.value })} placeholder="1200" />
                </div>
                <div className="field">
                  <label htmlFor="listing-from" className="label">Available from *</label>
                  <input id="listing-from" type="date" className="input" required value={listingForm.available_from}
                    onChange={(e) => setListingForm({ ...listingForm, available_from: e.target.value })} />
                </div>
                <div className="field">
                  <label htmlFor="listing-to" className="label">Available until</label>
                  <input id="listing-to" type="date" className="input" value={listingForm.available_to}
                    onChange={(e) => setListingForm({ ...listingForm, available_to: e.target.value })} />
                  <p className="hint">Leave blank if open-ended.</p>
                </div>
                <div className="field">
                  <label htmlFor="listing-photo" className="label">Photo URL</label>
                  <input id="listing-photo" className="input" maxLength={1000} value={listingForm.photo_url}
                    onChange={(e) => setListingForm({ ...listingForm, photo_url: e.target.value })} placeholder="https://…" />
                </div>
                <div className="field">
                  <label htmlFor="listing-transit" className="label">Transit notes</label>
                  <input id="listing-transit" className="input" maxLength={500} value={listingForm.transit_notes}
                    onChange={(e) => setListingForm({ ...listingForm, transit_notes: e.target.value })}
                    placeholder="e.g. 5 min walk to the light rail" />
                </div>
                <div className="field sm:col-span-2">
                  <label htmlFor="listing-description" className="label">Description</label>
                  <textarea id="listing-description" className="input" rows={3} maxLength={5000} value={listingForm.description}
                    onChange={(e) => setListingForm({ ...listingForm, description: e.target.value })}
                    placeholder="Roommates, utilities, lease details — no exact address." />
                </div>
                <div className="field">
                  <label htmlFor="listing-contact" className="label">Preferred contact</label>
                  <input id="listing-contact" className="input" maxLength={300} value={listingForm.contact_preference}
                    onChange={(e) => setListingForm({ ...listingForm, contact_preference: e.target.value })}
                    placeholder="e.g. WhatsApp after we connect" />
                </div>
                <div className="flex flex-col justify-end gap-2 pb-1">
                  <label className="flex items-center gap-2 text-sm text-ink-soft">
                    <input type="checkbox" checked={listingForm.furnished} className="h-4 w-4 accent-brand-600"
                      onChange={(e) => setListingForm({ ...listingForm, furnished: e.target.checked })} /> Furnished
                  </label>
                  <label className="flex items-center gap-2 text-sm text-ink-soft">
                    <input type="checkbox" checked={listingForm.contact_public} className="h-4 w-4 accent-brand-600"
                      onChange={(e) => setListingForm({ ...listingForm, contact_public: e.target.checked })} />
                    Show my contact preference to everyone (otherwise only after an accepted connection)
                  </label>
                  <label className="flex items-center gap-2 text-sm text-ink-soft">
                    <input type="checkbox" checked={listingForm.is_active} className="h-4 w-4 accent-brand-600"
                      onChange={(e) => setListingForm({ ...listingForm, is_active: e.target.checked })} /> Listing is live
                  </label>
                </div>
                <div className="flex gap-2 sm:col-span-2">
                  <button type="submit" className="btn btn-primary" disabled={saveListingMutation.isPending}>
                    {saveListingMutation.isPending ? 'Saving…' : editingListingId ? 'Save listing' : 'Post listing'}
                  </button>
                  <button type="button" className="btn btn-ghost" onClick={() => { setShowListingForm(false); setEditingListingId(null) }}>Cancel</button>
                </div>
              </form>
            )}

            <ErrorBanner error={listingsQuery.error} />
            {listingsQuery.isLoading && <ListSkeleton rows={2} />}
            {listingsQuery.data && listings.length === 0 && (
              <EmptyState
                title="No listings match"
                description="Nobody has posted a listing under these filters yet — listings only come from members, nothing is seeded. Try widening the filters, check the city guides, or post your own place if you're subletting."
              />
            )}
            {listings.length > 0 && (
              <ul className="grid gap-3 sm:grid-cols-2">
                {listings.map((listing) => (
                  <li key={listing.id} className="card flex flex-col overflow-hidden">
                    {listing.photo_url && (
                      <img src={listing.photo_url} alt={`Photo of ${LISTING_TYPE_LABELS[listing.listing_type].toLowerCase()} in ${listing.city}`}
                        className="h-40 w-full object-cover" loading="lazy" />
                    )}
                    <div className="flex flex-1 flex-col p-5">
                      <div className="flex items-start justify-between gap-2">
                        <p className="text-lg font-semibold tracking-tight text-ink">
                          {formatMoneyCents(listing.price_cents)}<span className="text-sm font-normal text-muted">/mo</span>
                        </p>
                        <div className="flex shrink-0 flex-wrap justify-end gap-1.5">
                          <span className="chip chip-neutral">{LISTING_TYPE_LABELS[listing.listing_type]}</span>
                          {listing.furnished && <span className="chip chip-brand">Furnished</span>}
                          {listing.is_mine && <span className="chip chip-brand">Yours</span>}
                        </div>
                      </div>
                      <p className="mt-1 text-sm font-medium text-ink">
                        {listing.city}{listing.neighborhood ? ` · ${listing.neighborhood}` : ''}
                      </p>
                      <p className="text-xs text-muted">
                        {formatIsoDate(listing.available_from)}
                        {listing.available_to ? ` – ${formatIsoDate(listing.available_to)}` : ' – open-ended'}
                        {' · '}by {listing.owner_name}
                      </p>
                      {listing.description && <p className="mt-2 flex-1 text-sm text-ink-soft">{listing.description}</p>}
                      {listing.transit_notes && (
                        <p className="mt-2 text-xs text-muted"><span className="font-medium text-ink-soft">Transit:</span> {listing.transit_notes}</p>
                      )}
                      <div className="mt-4">
                        {listing.contact_visible && listing.contact_preference ? (
                          <p className="text-xs text-muted">
                            <span className="font-medium text-ink-soft">Contact:</span> {listing.contact_preference}
                          </p>
                        ) : !listing.is_mine ? (
                          <p className="mb-2 text-xs text-muted">Contact details unlock after an accepted connection.</p>
                        ) : null}
                        {!listing.is_mine && connectControl(
                          { key: `listing-${listing.id}`, userId: listing.owner_id, name: listing.owner_name, kind: 'roommate' },
                          'Request connection',
                        )}
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            )}

            {myListingRows.length > 0 && (
              <section aria-labelledby="my-listings-heading" className="card mt-6 p-5">
                <h3 id="my-listings-heading" className="text-sm font-semibold text-ink">Your listings</h3>
                <ul className="mt-3 space-y-3">
                  {myListingRows.map((listing) => (
                    <li key={listing.id} className="flex flex-wrap items-center gap-2 border-b border-line pb-3 last:border-0 last:pb-0">
                      <span className="min-w-0 flex-1 text-sm">
                        <span className="font-medium text-ink">{listing.city}</span>
                        <span className="text-muted"> · {LISTING_TYPE_LABELS[listing.listing_type]} · {formatMoneyCents(listing.price_cents)}/mo · {formatIsoDate(listing.available_from)}</span>
                      </span>
                      <span className={`chip ${listing.is_active ? 'chip-brand' : 'chip-neutral'}`}>{listing.is_active ? 'Live' : 'Hidden'}</span>
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => startEditListing(listing)}>Edit</button>
                      <button type="button" className="btn btn-secondary btn-sm" disabled={toggleListingMutation.isPending}
                        onClick={() => toggleListingMutation.mutate({ id: listing.id, is_active: !listing.is_active })}>
                        {listing.is_active ? 'Hide' : 'Relist'}
                      </button>
                      <button type="button" className="btn btn-ghost btn-sm text-danger" disabled={deleteListingMutation.isPending}
                        onClick={() => { if (confirm('Delete this listing for good?')) deleteListingMutation.mutate(listing.id) }}>
                        Delete
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            <div className="mt-6">
              <ScamChecklist />
            </div>
          </div>
        )}

        {tab === 'roommates' && (
          <div role="tabpanel" aria-label="Roommates">
            <section aria-labelledby="roommate-profile-heading" className="card mb-6 p-5 sm:p-6">
              <h3 id="roommate-profile-heading" className="text-base font-semibold tracking-tight text-ink">
                {myProfile ? 'Your roommate profile' : 'Create your roommate profile'}
              </h3>
              <p className="mt-1 max-w-2xl text-sm text-muted">
                Matches need the same city and overlapping dates, then score budget, sleep,
                cleanliness, guests, languages, and school. Your contact preference is only shown
                after an accepted connection, and your email is never shown.
              </p>
              {myProfile && !myProfile.is_active && (
                <p className="mt-3"><span className="chip chip-warning">Profile hidden — save with “Show me in matches” checked to rejoin</span></p>
              )}
              <ErrorBanner error={myProfileQuery.error} />
              <form onSubmit={handleSaveProfile} className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                <div className="field">
                  <label htmlFor="rm-display-name" className="label">Display name</label>
                  <input id="rm-display-name" className="input" maxLength={120} value={profileForm.display_name}
                    onChange={(e) => setProfileForm({ ...profileForm, display_name: e.target.value })} />
                </div>
                <div className="field">
                  <label htmlFor="rm-city" className="label">City *</label>
                  <input id="rm-city" className="input" required maxLength={120} value={profileForm.city}
                    onChange={(e) => setProfileForm({ ...profileForm, city: e.target.value })} placeholder="e.g. Seattle" />
                </div>
                <div className="field">
                  <label htmlFor="rm-company" className="label">Company / internship</label>
                  <input id="rm-company" className="input" maxLength={200} value={profileForm.company}
                    onChange={(e) => setProfileForm({ ...profileForm, company: e.target.value })} />
                </div>
                <div className="field">
                  <label htmlFor="rm-school" className="label">School</label>
                  <input id="rm-school" className="input" maxLength={200} value={profileForm.school}
                    onChange={(e) => setProfileForm({ ...profileForm, school: e.target.value })} />
                </div>
                <div className="field">
                  <label htmlFor="rm-start" className="label">Start date *</label>
                  <input id="rm-start" type="date" className="input" required value={profileForm.start_date}
                    onChange={(e) => setProfileForm({ ...profileForm, start_date: e.target.value })} />
                </div>
                <div className="field">
                  <label htmlFor="rm-end" className="label">End date *</label>
                  <input id="rm-end" type="date" className="input" required value={profileForm.end_date}
                    onChange={(e) => setProfileForm({ ...profileForm, end_date: e.target.value })} />
                </div>
                <div className="field">
                  <label htmlFor="rm-budget" className="label">Max budget $/month</label>
                  <input id="rm-budget" className="input" inputMode="decimal" value={profileForm.budget}
                    onChange={(e) => setProfileForm({ ...profileForm, budget: e.target.value })} placeholder="1200" />
                </div>
                <div className="field">
                  <label htmlFor="rm-sleep" className="label">Sleep schedule</label>
                  <select id="rm-sleep" className="input" value={profileForm.sleep_schedule}
                    onChange={(e) => setProfileForm({ ...profileForm, sleep_schedule: e.target.value as '' | SleepSchedule })}>
                    <option value="">No preference</option>
                    <option value="early_bird">Early bird</option>
                    <option value="night_owl">Night owl</option>
                    <option value="flexible">Flexible</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="rm-cleanliness" className="label">Cleanliness (1–5)</label>
                  <select id="rm-cleanliness" className="input" value={profileForm.cleanliness}
                    onChange={(e) => setProfileForm({ ...profileForm, cleanliness: e.target.value })}>
                    <option value="">No preference</option>
                    {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}{n === 1 ? ' — relaxed' : n === 5 ? ' — spotless' : ''}</option>)}
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="rm-guests" className="label">Guests</label>
                  <select id="rm-guests" className="input" value={profileForm.guests_preference}
                    onChange={(e) => setProfileForm({ ...profileForm, guests_preference: e.target.value as '' | GuestsPreference })}>
                    <option value="">No preference</option>
                    <option value="frequent">Frequent</option>
                    <option value="occasional">Occasional</option>
                    <option value="rare">Rare</option>
                    <option value="no_guests">No guests</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="rm-gender-pref" className="label">Roommate gender preference</label>
                  <select id="rm-gender-pref" className="input" value={profileForm.gender_preference}
                    onChange={(e) => setProfileForm({ ...profileForm, gender_preference: e.target.value as GenderPreference })}>
                    <option value="any">Any</option>
                    <option value="female">Female</option>
                    <option value="male">Male</option>
                    <option value="nonbinary">Non-binary</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="rm-languages" className="label">Languages (comma-separated)</label>
                  <input id="rm-languages" className="input" value={profileForm.languages}
                    onChange={(e) => setProfileForm({ ...profileForm, languages: e.target.value })}
                    placeholder="e.g. English, Shona" />
                </div>
                <div className="field sm:col-span-2 lg:col-span-3">
                  <label htmlFor="rm-bio" className="label">Bio</label>
                  <textarea id="rm-bio" className="input" rows={3} maxLength={2000} value={profileForm.bio}
                    onChange={(e) => setProfileForm({ ...profileForm, bio: e.target.value })}
                    placeholder="Quiet on weeknights, cook a lot, looking near the light rail…" />
                </div>
                <div className="field">
                  <label htmlFor="rm-contact" className="label">Preferred contact</label>
                  <input id="rm-contact" className="input" maxLength={300} value={profileForm.contact_preference}
                    onChange={(e) => setProfileForm({ ...profileForm, contact_preference: e.target.value })}
                    placeholder="Shown only after an accepted connection" />
                </div>
                <div className="flex flex-col justify-end gap-2 pb-1 sm:col-span-2">
                  <label className="flex items-center gap-2 text-sm text-ink-soft">
                    <input type="checkbox" checked={profileForm.cohort_visible} className="h-4 w-4 accent-brand-600"
                      onChange={(e) => setProfileForm({ ...profileForm, cohort_visible: e.target.checked })} />
                    Show me in my city + season cohort
                  </label>
                  <label className="flex items-center gap-2 text-sm text-ink-soft">
                    <input type="checkbox" checked={profileForm.is_active} className="h-4 w-4 accent-brand-600"
                      onChange={(e) => setProfileForm({ ...profileForm, is_active: e.target.checked })} />
                    Show me in matches
                  </label>
                </div>
                <div className="flex flex-wrap gap-2 sm:col-span-2 lg:col-span-3">
                  <button type="submit" className="btn btn-primary" disabled={saveProfileMutation.isPending || myProfileQuery.isLoading}>
                    {saveProfileMutation.isPending ? 'Saving…' : myProfile ? 'Save profile' : 'Create profile & see matches'}
                  </button>
                  {myProfile?.is_active && (
                    <button type="button" className="btn btn-secondary" disabled={deactivateProfileMutation.isPending}
                      onClick={() => { if (confirm('Hide your profile from matches and cohorts?')) deactivateProfileMutation.mutate() }}>
                      Hide my profile
                    </button>
                  )}
                </div>
              </form>
            </section>

            <section aria-labelledby="matches-heading" className="mb-6">
              <h3 id="matches-heading" className="text-base font-semibold tracking-tight text-ink">Your matches</h3>
              {!myProfile && !myProfileQuery.isLoading && (
                <div className="mt-3">
                  <EmptyState title="No profile yet" description="Create a roommate profile above and matches in your city with overlapping dates will appear here, scored out of 100." />
                </div>
              )}
              {myProfile && !myProfile.is_active && (
                <div className="mt-3">
                  <EmptyState title="Your profile is hidden" description="Reactivate it above to see matches again." />
                </div>
              )}
              <ErrorBanner error={matchesQuery.error} />
              {matchesQuery.isLoading && <div className="mt-3"><ListSkeleton rows={2} /></div>}
              {matchesQuery.data && matches.length === 0 && (
                <div className="mt-3">
                  <EmptyState
                    title="No matches yet"
                    description="Nobody else with an active profile in your city and overlapping dates has opted in yet — matches only come from real member profiles. Check back, widen your dates, or look at listings and your cohort meanwhile."
                  />
                </div>
              )}
              {matches.length > 0 && (
                <ul className="mt-3 grid gap-3 sm:grid-cols-2">
                  {matches.map((match) => (
                    <li key={match.profile.id} className="card flex flex-col p-5">
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <h4 className="truncate text-sm font-semibold text-ink">{match.profile.display_name}</h4>
                          <p className="text-xs text-muted">
                            {[match.profile.company, match.profile.school].filter(Boolean).join(' · ') || match.profile.city}
                          </p>
                        </div>
                        <div className="shrink-0 text-right">
                          <p className="text-xl font-semibold tracking-tight text-brand-700">{Math.round(match.score)}</p>
                          <p className="text-[11px] text-muted">match score / 100</p>
                        </div>
                      </div>
                      <p className="mt-2 text-xs text-muted">
                        {formatIsoDate(match.profile.start_date)} – {formatIsoDate(match.profile.end_date)}
                        {' · '}{match.overlap_days} overlapping days
                        {match.profile.budget_max_cents ? ` · up to ${formatMoneyCents(match.profile.budget_max_cents)}/mo` : ''}
                      </p>
                      {match.profile.bio && <p className="mt-2 text-sm text-ink-soft">{match.profile.bio}</p>}
                      <div className="mt-3 flex flex-wrap gap-1.5">
                        {match.reasons.map((reason) => (
                          <span key={reason} className="chip chip-brand">{prettify(reason)}</span>
                        ))}
                        {match.profile.sleep_schedule && <span className="chip chip-neutral">{prettify(match.profile.sleep_schedule)}</span>}
                        {match.profile.cleanliness && <span className="chip chip-neutral">Cleanliness {match.profile.cleanliness}/5</span>}
                        {match.profile.guests_preference && <span className="chip chip-neutral">Guests: {prettify(match.profile.guests_preference)}</span>}
                        {match.profile.languages.map((language) => (
                          <span key={language} className="chip chip-neutral">{language}</span>
                        ))}
                      </div>
                      <dl className="mt-4 space-y-1.5" aria-label={`Score breakdown for ${match.profile.display_name}`}>
                        {Object.entries(match.breakdown)
                          .sort((a, b) => b[1] - a[1])
                          .map(([key, value]) => (
                            <div key={key} className="flex items-center gap-2 text-xs">
                              <dt className="w-28 shrink-0 text-muted">{breakdownLabel(key)}</dt>
                              <dd className="flex flex-1 items-center gap-2">
                                <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-subtle">
                                  <span className="block h-full rounded-full bg-brand-500"
                                    style={{ width: `${Math.min(100, (value / (BREAKDOWN_MAX[key] ?? (value || 1))) * 100)}%` }} />
                                </span>
                                <span className="w-12 shrink-0 text-right tabular-nums text-ink-soft">
                                  {value}{BREAKDOWN_MAX[key] ? `/${BREAKDOWN_MAX[key]}` : ''}
                                </span>
                              </dd>
                            </div>
                          ))}
                      </dl>
                      <div className="mt-4">
                        {match.profile.contact_visible && match.profile.contact_preference && (
                          <p className="mb-2 text-xs text-muted">
                            <span className="font-medium text-ink-soft">Contact:</span> {match.profile.contact_preference}
                          </p>
                        )}
                        {connectControl(
                          { key: `match-${match.profile.id}`, userId: match.profile.user_id, name: match.profile.display_name, kind: 'roommate' },
                          'Connect as roommates',
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section aria-labelledby="connections-heading" className="card p-5">
              <h3 id="connections-heading" className="text-sm font-semibold text-ink">Connections</h3>
              <p className="mt-1 text-xs text-muted">Accepting a connection unlocks contact preferences for both of you. Blocking hides you from each other across listings, matches, and cohorts.</p>
              <ErrorBanner error={connectionsQuery.error} />
              {connectionsQuery.data && sentConnections.length === 0 && receivedConnections.length === 0 && (
                <p className="mt-3 text-sm text-muted">No connection requests yet. Connect from a listing, a match, or your cohort.</p>
              )}
              <div className="mt-3 grid gap-5 lg:grid-cols-2">
                {receivedConnections.length > 0 && (
                  <div>
                    <h4 className="text-xs font-semibold tracking-wide text-muted uppercase">Received</h4>
                    <ul className="mt-2 space-y-3">
                      {receivedConnections.map((connection) => (
                        <li key={connection.id} className="border-b border-line pb-3 last:border-0 last:pb-0">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="text-sm font-medium text-ink">{connection.other_name}
                              <span className="ml-2 chip chip-neutral">{connection.kind}</span>
                            </span>
                            <span className={`chip ${connection.status === 'accepted' ? 'chip-brand' : connection.status === 'pending' ? 'chip-warning' : 'chip-neutral'}`}>{connection.status}</span>
                          </div>
                          {connection.message && <p className="mt-1 text-sm text-ink-soft">{connection.message}</p>}
                          <p className="mt-1 text-xs text-muted">{formatIsoDate(connection.created_at)}</p>
                          {connection.status === 'pending' && (
                            <div className="mt-2 flex flex-wrap gap-2">
                              <button type="button" className="btn btn-primary btn-sm" disabled={respondMutation.isPending}
                                onClick={() => respondMutation.mutate({ id: connection.id, status: 'accepted' })}>Accept</button>
                              <button type="button" className="btn btn-secondary btn-sm" disabled={respondMutation.isPending}
                                onClick={() => respondMutation.mutate({ id: connection.id, status: 'declined' })}>Decline</button>
                              <button type="button" className="btn btn-ghost btn-sm text-danger" disabled={blockMutation.isPending}
                                onClick={() => { if (confirm(`Block ${connection.other_name}?`)) blockMutation.mutate(connection.id) }}>Block</button>
                            </div>
                          )}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {sentConnections.length > 0 && (
                  <div>
                    <h4 className="text-xs font-semibold tracking-wide text-muted uppercase">Sent</h4>
                    <ul className="mt-2 space-y-3">
                      {sentConnections.map((connection) => (
                        <li key={connection.id} className="border-b border-line pb-3 last:border-0 last:pb-0">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="text-sm font-medium text-ink">{connection.other_name}
                              <span className="ml-2 chip chip-neutral">{connection.kind}</span>
                            </span>
                            <span className={`chip ${connection.status === 'accepted' ? 'chip-brand' : connection.status === 'pending' ? 'chip-warning' : 'chip-neutral'}`}>{connection.status}</span>
                          </div>
                          {connection.message && <p className="mt-1 text-sm text-ink-soft">{connection.message}</p>}
                          <p className="mt-1 text-xs text-muted">{formatIsoDate(connection.created_at)}</p>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            </section>
          </div>
        )}

        {tab === 'cohorts' && (
          <div role="tabpanel" aria-label="Cohorts">
            <p className="mb-4 max-w-2xl text-sm text-muted">
              Your cohort is everyone arriving in the same city and season who opted in
              (“Show me in my city + season cohort” on your roommate profile). Cohorts are
              members-only: you need an active roommate profile in that city to view or post.
            </p>
            <form
              className="card mb-4 grid gap-3 p-4 sm:grid-cols-3"
              onSubmit={(event) => {
                event.preventDefault()
                if (!cohortCity.trim() || !/^(spring|summer|fall|winter)-\d{4}$/.test(cohortSeason.trim())) {
                  toast.show('Season must look like summer-2027', 'error')
                  return
                }
                setAppliedCohort({ city: cohortCity.trim(), season: cohortSeason.trim() })
              }}
            >
              <div className="field">
                <label htmlFor="cohort-city" className="label">City</label>
                <input id="cohort-city" className="input" value={cohortCity}
                  onChange={(e) => setCohortCity(e.target.value)} placeholder="e.g. Seattle" />
              </div>
              <div className="field">
                <label htmlFor="cohort-season" className="label">Season</label>
                <input id="cohort-season" className="input" value={cohortSeason}
                  onChange={(e) => setCohortSeason(e.target.value)} placeholder="summer-2027"
                  pattern="(spring|summer|fall|winter)-[0-9]{4}" />
                <p className="hint">Derived from your start date — December counts as the following winter.</p>
              </div>
              <div className="flex items-end pb-0.5">
                <button type="submit" className="btn btn-primary">View cohort</button>
              </div>
            </form>

            {!myProfile && !myProfileQuery.isLoading && (
              <EmptyState
                title="Create a roommate profile first"
                description="Cohorts are members-only. Add your city and dates on the Roommates tab, opt in to cohort visibility, and your cohort will load here."
                action={<button type="button" className="btn btn-primary" onClick={() => setTab('roommates')}>Go to Roommates</button>}
              />
            )}
            <ErrorBanner error={cohortQuery.error} />
            {cohortQuery.isLoading && <ListSkeleton rows={2} />}
            {cohortQuery.data && (
              <div className="grid gap-4 lg:grid-cols-5">
                <section aria-labelledby="cohort-members-heading" className="card p-5 lg:col-span-2">
                  <h3 id="cohort-members-heading" className="text-sm font-semibold text-ink">
                    {cohortQuery.data.city} · {prettify(cohortQuery.data.season.replace('-', ' '))}
                  </h3>
                  <p className="mt-1 text-xs text-muted">{cohortQuery.data.member_count} opted-in member{cohortQuery.data.member_count === 1 ? '' : 's'}</p>
                  {cohortQuery.data.members.length === 0 ? (
                    <p className="mt-3 text-sm text-muted">
                      Nobody has opted in to this cohort yet — including possibly you. Turn on
                      “Show me in my city + season cohort” on your roommate profile to appear here.
                    </p>
                  ) : (
                    <ul className="mt-3 space-y-3">
                      {cohortQuery.data.members.map((member) => (
                        <li key={member.user_id} className="border-b border-line pb-3 last:border-0 last:pb-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-sm font-medium text-ink">{member.display_name}</span>
                            {member.is_me && <span className="chip chip-brand">You</span>}
                          </div>
                          <p className="text-xs text-muted">
                            {[member.company, member.school].filter(Boolean).join(' · ')}
                            {(member.company || member.school) ? ' · ' : ''}
                            {formatIsoDate(member.start_date)} – {formatIsoDate(member.end_date)}
                          </p>
                          {!member.is_me && (
                            <div className="mt-2">
                              {connectControl(
                                { key: `cohort-${member.user_id}`, userId: member.user_id, name: member.display_name, kind: 'friend' },
                                'Connect',
                              )}
                            </div>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                </section>

                <section aria-labelledby="cohort-posts-heading" className="lg:col-span-3">
                  <div className="card mb-4 p-5">
                    <h3 id="cohort-posts-heading" className="text-sm font-semibold text-ink">Cohort board</h3>
                    <form
                      className="mt-3 grid gap-3"
                      onSubmit={(event) => {
                        event.preventDefault()
                        if (!postForm.title.trim() || !postForm.body.trim()) {
                          toast.show('Add a title and a message', 'error')
                          return
                        }
                        postMutation.mutate()
                      }}
                    >
                      <div className="field">
                        <label htmlFor="cohort-post-title" className="label">Post title *</label>
                        <input id="cohort-post-title" className="input" required maxLength={200} value={postForm.title}
                          onChange={(e) => setPostForm({ ...postForm, title: e.target.value })}
                          placeholder="e.g. Anyone landing the first week of June?" />
                      </div>
                      <div className="field">
                        <label htmlFor="cohort-post-body" className="label">Message *</label>
                        <textarea id="cohort-post-body" className="input" required rows={3} maxLength={5000} value={postForm.body}
                          onChange={(e) => setPostForm({ ...postForm, body: e.target.value })}
                          placeholder="Meetups, housing leads, airport rides, questions about the city…" />
                      </div>
                      <div className="flex flex-wrap items-end gap-3">
                        <div className="field">
                          <label htmlFor="cohort-post-date" className="label">Event date (optional)</label>
                          <input id="cohort-post-date" type="date" className="input" value={postForm.event_date}
                            onChange={(e) => setPostForm({ ...postForm, event_date: e.target.value })} />
                        </div>
                        <button type="submit" className="btn btn-primary" disabled={postMutation.isPending}>
                          {postMutation.isPending ? 'Posting…' : 'Post to cohort'}
                        </button>
                      </div>
                    </form>
                  </div>

                  {cohortQuery.data.posts.length === 0 ? (
                    <EmptyState title="No posts yet" description="Be the first: introduce yourself, ask about neighborhoods, or plan a first-week meetup." />
                  ) : (
                    <ul className="space-y-3">
                      {cohortQuery.data.posts.map((post) => (
                        <li key={post.id} className="card p-5">
                          <div className="flex flex-wrap items-center gap-2">
                            <h4 className="text-sm font-semibold text-ink">{post.title}</h4>
                            {post.is_mine && <span className="chip chip-brand">You</span>}
                            {post.event_date && <span className="chip chip-neutral">{formatIsoDate(post.event_date)}</span>}
                          </div>
                          <p className="mt-1 text-xs text-muted">{post.author_name} · {formatIsoDate(post.created_at)}</p>
                          <p className="mt-2 text-sm whitespace-pre-wrap text-ink-soft">{post.body}</p>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>
              </div>
            )}
          </div>
        )}

        {tab === 'guides' && (
          <div role="tabpanel" aria-label="City guides">
            <p className="mb-4 max-w-2xl text-sm text-muted">
              Rough summer-sublet estimates for a room — not live listings. Always verify current
              prices, the lease, and that subletting is allowed before paying anything.
            </p>
            <ul className="mb-6 grid gap-3 sm:grid-cols-2">
              {CITY_GUIDES.map((guide) => (
                <li key={guide.city} className="card p-5">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <h3 className="text-sm font-semibold text-ink">{guide.city}</h3>
                    <span className="chip chip-brand">{guide.typicalRoom}</span>
                  </div>
                  <h4 className="mt-3 text-xs font-semibold tracking-wide text-muted uppercase">Where students look</h4>
                  <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm text-ink-soft">
                    {guide.whereStudentsLook.map((place) => <li key={place}>{place}</li>)}
                  </ul>
                  <p className="mt-3 text-sm text-muted">
                    <span className="font-medium text-ink-soft">Transit:</span> {guide.transitNote}
                  </p>
                  <button type="button" className="btn btn-secondary btn-sm mt-4"
                    onClick={() => {
                      // Guide names are regions; listings store a single city.
                      const searchCity =
                        guide.city === 'San Francisco Bay Area' ? 'San Francisco' : guide.city
                      setFilterDraft((old) => ({ ...old, city: searchCity }))
                      setAppliedFilters({ city: searchCity })
                      setTab('listings')
                    }}>
                    See listings in {guide.city}
                  </button>
                </li>
              ))}
            </ul>
            <ScamChecklist />
          </div>
        )}
      </main>
    </div>
  )
}
