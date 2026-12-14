"""Housing / roommates / friends / cohorts endpoints (Phase 7).

Privacy rules enforced here:
- Listings carry city + neighborhood only; no address exists to leak.
- ``contact_preference`` (listing or roommate profile) is returned only to
  its owner, to a user with an accepted connection to the owner, or — for
  listings only — when the owner set ``contact_public``. Otherwise it is
  null and listings carry ``contact_hint="request connection"``.
- Account emails are never returned for owners, profiles, connections, or
  cohort members/posts — display names only.
- A block (either direction, either kind) hides the other party's
  listings, match profile, cohort membership, and cohort posts, and stops
  new connection requests between the pair.
- Cohort members are opt-in only (active profile + ``cohort_visible`` +
  same city + season derived from start_date). Reading a cohort and
  posting to it require the caller's own active roommate profile in that
  city.
- Nothing is seeded: empty lists are the honest state until users opt in.
"""

import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.housing import (
    CohortPost,
    ConnectionRequest,
    HousingListing,
    RoommateProfile,
)
from app.models.user import User
from app.schemas.housing import (
    CohortMember,
    CohortPostCreate,
    CohortPostRead,
    CohortPostsResponse,
    CohortResponse,
    ConnectionBlock,
    ConnectionCreate,
    ConnectionRead,
    ConnectionRespond,
    ConnectionsResponse,
    ListingCreate,
    ListingListResponse,
    ListingRead,
    ListingType,
    ListingUpdate,
    RoommateMatch,
    RoommateMatchesResponse,
    RoommateProfileRead,
    RoommateProfileUpdate,
    RoommateProfileUpsert,
)
from app.services import housing_service

router = APIRouter(prefix="/housing", tags=["housing"])

_SEASON = re.compile(r"^(spring|summer|fall|winter)-\d{4}$")


def _display_name(db: Session, user_id: int, profile: RoommateProfile | None = None) -> str:
    if profile is not None and profile.display_name:
        return profile.display_name
    user = db.get(User, user_id)
    return (user.full_name or "").strip() if user else ""


def _own_profile(db: Session, user_id: int) -> RoommateProfile | None:
    return db.scalar(select(RoommateProfile).where(RoommateProfile.user_id == user_id))


# --------------------------------------------------------------------------
# Listings
# --------------------------------------------------------------------------


def _listing_read(
    db: Session, listing: HousingListing, viewer_id: int, accepted_ids: set[int]
) -> ListingRead:
    visible = (
        listing.owner_id == viewer_id or listing.contact_public or listing.owner_id in accepted_ids
    )
    return ListingRead(
        id=listing.id,
        owner_id=listing.owner_id,
        owner_name=_display_name(db, listing.owner_id),
        is_mine=listing.owner_id == viewer_id,
        city=listing.city,
        neighborhood=listing.neighborhood,
        listing_type=listing.listing_type,  # type: ignore[arg-type]
        price_cents=listing.price_cents,
        available_from=listing.available_from,
        available_to=listing.available_to,
        furnished=listing.furnished,
        transit_notes=listing.transit_notes,
        photo_url=listing.photo_url,
        contact_preference=listing.contact_preference if visible else None,
        contact_visible=visible,
        contact_hint=None if visible else "request connection",
        contact_public=listing.contact_public,
        description=listing.description,
        is_active=listing.is_active,
        created_at=listing.created_at,
        updated_at=listing.updated_at,
    )


@router.post("/listings", response_model=ListingRead, status_code=201)
def create_listing(
    payload: ListingCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    listing = HousingListing(owner_id=current_user.id, **payload.model_dump())
    db.add(listing)
    db.commit()
    db.refresh(listing)
    return _listing_read(db, listing, current_user.id, set())


@router.get("/listings", response_model=ListingListResponse)
def search_listings(
    city: str | None = Query(default=None),
    available_from: date | None = Query(default=None),
    available_to: date | None = Query(default=None),
    max_price_cents: int | None = Query(default=None, gt=0),
    listing_type: ListingType | None = Query(default=None),
    furnished: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Active listings, newest first. ``available_from``/``available_to``
    describe the window the caller needs; a listing matches when its
    availability overlaps that window (open-ended listings always overlap
    on the end side). Blocked owners' listings are hidden."""
    if available_from is not None and available_to is not None and available_to < available_from:
        raise HTTPException(
            status_code=422, detail="available_to must be on or after available_from"
        )
    query = select(HousingListing).where(HousingListing.is_active.is_(True))
    if max_price_cents is not None:
        query = query.where(HousingListing.price_cents <= max_price_cents)
    if listing_type is not None:
        query = query.where(HousingListing.listing_type == listing_type)
    if furnished is not None:
        query = query.where(HousingListing.furnished.is_(furnished))
    listings = list(
        db.scalars(query.order_by(HousingListing.created_at.desc(), HousingListing.id.desc()))
    )
    blocked = housing_service.blocked_user_ids(db, current_user.id)
    listings = [item for item in listings if item.owner_id not in blocked]
    if city is not None:
        wanted = housing_service.normalize_city(city)
        listings = [
            item for item in listings if housing_service.normalize_city(item.city) == wanted
        ]
    if available_from is not None or available_to is not None:
        # A missing bound is open: from = any start, to = any end.
        window_start = available_from or date.min
        window_end = available_to  # None = open-ended
        listings = [
            item
            for item in listings
            if housing_service.overlap_days(
                item.available_from, item.available_to, window_start, window_end
            )
            > 0
        ]
    accepted = housing_service.accepted_user_ids(db, current_user.id)
    reads = [_listing_read(db, item, current_user.id, accepted) for item in listings]
    return ListingListResponse(listings=reads, count=len(reads))


@router.get("/listings/mine", response_model=ListingListResponse)
def my_listings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """The caller's own listings, active and inactive."""
    listings = list(
        db.scalars(
            select(HousingListing)
            .where(HousingListing.owner_id == current_user.id)
            .order_by(HousingListing.created_at.desc(), HousingListing.id.desc())
        )
    )
    reads = [_listing_read(db, item, current_user.id, set()) for item in listings]
    return ListingListResponse(listings=reads, count=len(reads))


def _visible_listing_or_404(db: Session, listing_id: int, viewer_id: int) -> HousingListing:
    listing = db.get(HousingListing, listing_id)
    if listing is None:
        raise HTTPException(status_code=404, detail="Listing not found")
    if listing.owner_id != viewer_id and (
        not listing.is_active or listing.owner_id in housing_service.blocked_user_ids(db, viewer_id)
    ):
        raise HTTPException(status_code=404, detail="Listing not found")
    return listing


@router.get("/listings/{listing_id}", response_model=ListingRead)
def get_listing(
    listing_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    listing = _visible_listing_or_404(db, listing_id, current_user.id)
    accepted = housing_service.accepted_user_ids(db, current_user.id)
    return _listing_read(db, listing, current_user.id, accepted)


def _own_listing_or_404(db: Session, listing_id: int, owner_id: int) -> HousingListing:
    listing = db.get(HousingListing, listing_id)
    if listing is None or listing.owner_id != owner_id:
        raise HTTPException(status_code=404, detail="Listing not found")
    return listing


@router.patch("/listings/{listing_id}", response_model=ListingRead)
def update_listing(
    listing_id: int,
    payload: ListingUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    listing = _own_listing_or_404(db, listing_id, current_user.id)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(listing, field, value)
    if listing.available_to is not None and listing.available_to < listing.available_from:
        db.rollback()
        raise HTTPException(
            status_code=422, detail="available_to must be on or after available_from"
        )
    db.commit()
    db.refresh(listing)
    return _listing_read(db, listing, current_user.id, set())


@router.delete("/listings/{listing_id}", status_code=204)
def delete_listing(
    listing_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    listing = _own_listing_or_404(db, listing_id, current_user.id)
    db.delete(listing)
    db.commit()


# --------------------------------------------------------------------------
# Roommate profile + matches
# --------------------------------------------------------------------------


def _profile_read(
    db: Session, profile: RoommateProfile, viewer_id: int, accepted_ids: set[int]
) -> RoommateProfileRead:
    visible = profile.user_id == viewer_id or profile.user_id in accepted_ids
    return RoommateProfileRead(
        id=profile.id,
        user_id=profile.user_id,
        display_name=_display_name(db, profile.user_id, profile),
        is_me=profile.user_id == viewer_id,
        city=profile.city,
        company=profile.company,
        start_date=profile.start_date,
        end_date=profile.end_date,
        budget_max_cents=profile.budget_max_cents,
        sleep_schedule=profile.sleep_schedule,  # type: ignore[arg-type]
        cleanliness=profile.cleanliness,
        guests_preference=profile.guests_preference,  # type: ignore[arg-type]
        gender_preference=profile.gender_preference,  # type: ignore[arg-type]
        languages=list(profile.languages or []),
        school=profile.school,
        bio=profile.bio,
        contact_preference=profile.contact_preference if visible else None,
        contact_visible=visible,
        cohort_visible=profile.cohort_visible,
        is_active=profile.is_active,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


@router.get("/roommates/me", response_model=RoommateProfileRead)
def get_my_roommate_profile(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    profile = _own_profile(db, current_user.id)
    if profile is None:
        raise HTTPException(status_code=404, detail="No roommate profile yet")
    return _profile_read(db, profile, current_user.id, set())


@router.post("/roommates/me", response_model=RoommateProfileRead)
def upsert_my_roommate_profile(
    payload: RoommateProfileUpsert,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create (201) or replace (200) the caller's roommate profile."""
    profile = _own_profile(db, current_user.id)
    created = profile is None
    if profile is None:
        profile = RoommateProfile(user_id=current_user.id)
        db.add(profile)
    for field, value in payload.model_dump().items():
        setattr(profile, field, value)
    db.commit()
    db.refresh(profile)
    response.status_code = 201 if created else 200
    return _profile_read(db, profile, current_user.id, set())


@router.patch("/roommates/me", response_model=RoommateProfileRead)
def update_my_roommate_profile(
    payload: RoommateProfileUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    profile = _own_profile(db, current_user.id)
    if profile is None:
        raise HTTPException(status_code=404, detail="No roommate profile yet")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(profile, field, value)
    if profile.end_date < profile.start_date:
        db.rollback()
        raise HTTPException(status_code=422, detail="end_date must be on or after start_date")
    db.commit()
    db.refresh(profile)
    return _profile_read(db, profile, current_user.id, set())


@router.delete("/roommates/me", response_model=RoommateProfileRead)
def deactivate_my_roommate_profile(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Opt out of matches/cohorts. The profile is kept so rejoining later
    (POST /housing/roommates/me) restores it."""
    profile = _own_profile(db, current_user.id)
    if profile is None:
        raise HTTPException(status_code=404, detail="No roommate profile yet")
    profile.is_active = False
    db.commit()
    db.refresh(profile)
    return _profile_read(db, profile, current_user.id, set())


@router.get("/roommates/matches", response_model=RoommateMatchesResponse)
def roommate_matches(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Scored matches for the caller's active profile, best first. Same
    city and overlapping dates are required; see housing_service for the
    scoring breakdown. Blocked and inactive profiles never appear."""
    me = _own_profile(db, current_user.id)
    if me is None:
        raise HTTPException(
            status_code=404,
            detail="Create a roommate profile first to see matches",
        )
    if not me.is_active:
        raise HTTPException(
            status_code=409,
            detail="Your roommate profile is inactive; reactivate it to see matches",
        )
    blocked = housing_service.blocked_user_ids(db, current_user.id)
    accepted = housing_service.accepted_user_ids(db, current_user.id)
    candidates = list(
        db.scalars(
            select(RoommateProfile).where(
                RoommateProfile.is_active.is_(True),
                RoommateProfile.user_id != current_user.id,
            )
        )
    )
    matches: list[RoommateMatch] = []
    for candidate in candidates:
        if candidate.user_id in blocked:
            continue
        scored = housing_service.score_match(me, candidate)
        if scored is None:
            continue
        score, breakdown, reasons, overlap = scored
        matches.append(
            RoommateMatch(
                profile=_profile_read(db, candidate, current_user.id, accepted),
                score=score,
                breakdown=breakdown,
                reasons=reasons,
                overlap_days=overlap,
            )
        )
    matches.sort(key=lambda match: (-match.score, match.profile.id))
    return RoommateMatchesResponse(matches=matches, count=len(matches))


# --------------------------------------------------------------------------
# Connections
# --------------------------------------------------------------------------


def _connection_read(db: Session, row: ConnectionRequest, viewer_id: int) -> ConnectionRead:
    other_id = row.recipient_id if row.requester_id == viewer_id else row.requester_id
    return ConnectionRead(
        id=row.id,
        requester_id=row.requester_id,
        recipient_id=row.recipient_id,
        other_user_id=other_id,
        other_name=_display_name(db, other_id, _own_profile(db, other_id)),
        direction="sent" if row.requester_id == viewer_id else "received",
        kind=row.kind,  # type: ignore[arg-type]
        message=row.message,
        status=row.status,  # type: ignore[arg-type]
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.post("/connections", response_model=ConnectionRead, status_code=201)
def create_connection(
    payload: ConnectionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Send a roommate/friend connection request. One row per pair per
    kind: a pending/accepted row in either direction is a 409, a declined
    row is revived as a fresh pending request, and a blocked pair is 403."""
    if payload.recipient_id == current_user.id:
        raise HTTPException(
            status_code=400, detail="You cannot send a connection request to yourself"
        )
    if db.get(User, payload.recipient_id) is None:
        raise HTTPException(status_code=404, detail="User not found")
    rows = housing_service.pair_connections(db, current_user.id, payload.recipient_id)
    if any(row.status == "blocked" for row in rows):
        raise HTTPException(status_code=403, detail="This connection is blocked")
    same_kind = [row for row in rows if row.kind == payload.kind]
    for row in same_kind:
        if row.status in ("pending", "accepted"):
            raise HTTPException(
                status_code=409,
                detail=f"A {payload.kind} connection with this user is already {row.status}",
            )
    declined = next((row for row in same_kind if row.status == "declined"), None)
    if declined is not None:
        declined.requester_id = current_user.id
        declined.recipient_id = payload.recipient_id
        declined.message = payload.message
        declined.status = "pending"
        db.commit()
        db.refresh(declined)
        return _connection_read(db, declined, current_user.id)
    row = ConnectionRequest(
        requester_id=current_user.id,
        recipient_id=payload.recipient_id,
        kind=payload.kind,
        message=payload.message,
        status="pending",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _connection_read(db, row, current_user.id)


@router.get("/connections", response_model=ConnectionsResponse)
def list_connections(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    sent = list(
        db.scalars(
            select(ConnectionRequest)
            .where(ConnectionRequest.requester_id == current_user.id)
            .order_by(ConnectionRequest.created_at.desc(), ConnectionRequest.id.desc())
        )
    )
    received = list(
        db.scalars(
            select(ConnectionRequest)
            .where(ConnectionRequest.recipient_id == current_user.id)
            .order_by(ConnectionRequest.created_at.desc(), ConnectionRequest.id.desc())
        )
    )
    return ConnectionsResponse(
        sent=[_connection_read(db, row, current_user.id) for row in sent],
        received=[_connection_read(db, row, current_user.id) for row in received],
    )


@router.patch("/connections/{connection_id}", response_model=ConnectionRead)
def respond_to_connection(
    connection_id: int,
    payload: ConnectionRespond,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Recipient accepts/declines. Repeating the same decision is a no-op;
    reversing a decision (or answering a blocked row) is a 409. Accepting
    unlocks contact_preference for both sides."""
    row = db.get(ConnectionRequest, connection_id)
    if row is None or current_user.id not in (row.requester_id, row.recipient_id):
        raise HTTPException(status_code=404, detail="Connection not found")
    if row.recipient_id != current_user.id:
        raise HTTPException(
            status_code=403,
            detail="Only the recipient can accept or decline this request",
        )
    if row.status != "pending":
        if row.status == payload.status:
            return _connection_read(db, row, current_user.id)
        raise HTTPException(status_code=409, detail=f"This connection is already {row.status}")
    row.status = payload.status
    db.commit()
    db.refresh(row)
    return _connection_read(db, row, current_user.id)


@router.post("/connections/block", response_model=ConnectionRead)
def block_user(
    payload: ConnectionBlock,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Block a user outright. Reuses the pair's existing row of that kind
    when there is one; the block itself applies to both kinds."""
    if payload.user_id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot block yourself")
    if db.get(User, payload.user_id) is None:
        raise HTTPException(status_code=404, detail="User not found")
    rows = housing_service.pair_connections(db, current_user.id, payload.user_id)
    row = next((item for item in rows if item.kind == payload.kind), None)
    if row is None:
        row = ConnectionRequest(
            requester_id=current_user.id,
            recipient_id=payload.user_id,
            kind=payload.kind,
            message="",
            status="blocked",
        )
        db.add(row)
    else:
        row.requester_id = current_user.id
        row.recipient_id = payload.user_id
        row.status = "blocked"
    db.commit()
    db.refresh(row)
    return _connection_read(db, row, current_user.id)


@router.post("/connections/{connection_id}/block", response_model=ConnectionRead)
def block_connection(
    connection_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Block the other party of an existing connection row."""
    row = db.get(ConnectionRequest, connection_id)
    if row is None or current_user.id not in (row.requester_id, row.recipient_id):
        raise HTTPException(status_code=404, detail="Connection not found")
    other_id = row.recipient_id if row.requester_id == current_user.id else row.requester_id
    row.requester_id = current_user.id
    row.recipient_id = other_id
    row.status = "blocked"
    db.commit()
    db.refresh(row)
    return _connection_read(db, row, current_user.id)


# --------------------------------------------------------------------------
# Cohorts (derived city + season; posts are the only stored content)
# --------------------------------------------------------------------------


def _require_cohort_access(db: Session, city: str, season: str, viewer_id: int) -> RoommateProfile:
    if not _SEASON.match(season):
        raise HTTPException(
            status_code=422,
            detail="season must look like summer-2027 (spring/summer/fall/winter-YYYY)",
        )
    profile = _own_profile(db, viewer_id)
    if (
        profile is None
        or not profile.is_active
        or housing_service.normalize_city(profile.city) != housing_service.normalize_city(city)
    ):
        raise HTTPException(
            status_code=403,
            detail="Cohorts are for members: you need an active roommate profile in this city",
        )
    return profile


def _cohort_posts(db: Session, city: str, season: str, viewer_id: int) -> list[CohortPostRead]:
    blocked = housing_service.blocked_user_ids(db, viewer_id)
    posts = list(
        db.scalars(
            select(CohortPost)
            .where(CohortPost.season == season)
            .order_by(CohortPost.created_at.desc(), CohortPost.id.desc())
        )
    )
    wanted = housing_service.normalize_city(city)
    reads: list[CohortPostRead] = []
    for post in posts:
        if housing_service.normalize_city(post.city) != wanted:
            continue
        if post.author_id in blocked:
            continue
        reads.append(
            CohortPostRead(
                id=post.id,
                author_id=post.author_id,
                author_name=_display_name(db, post.author_id, _own_profile(db, post.author_id)),
                is_mine=post.author_id == viewer_id,
                city=post.city,
                season=post.season,
                title=post.title,
                body=post.body,
                event_date=post.event_date,
                created_at=post.created_at,
            )
        )
    return reads


@router.get("/cohorts/{city}/{season}", response_model=CohortResponse)
def get_cohort(
    city: str,
    season: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Opt-in members (active + cohort_visible + this city + season derived
    from their start_date) plus the cohort's posts. Members-only: the
    caller needs an active roommate profile in this city. Blocked members
    and their posts are hidden from the caller."""
    _require_cohort_access(db, city, season, current_user.id)
    blocked = housing_service.blocked_user_ids(db, current_user.id)
    wanted = housing_service.normalize_city(city)
    profiles = list(
        db.scalars(
            select(RoommateProfile).where(
                RoommateProfile.is_active.is_(True),
                RoommateProfile.cohort_visible.is_(True),
            )
        )
    )
    members: list[CohortMember] = []
    for profile in profiles:
        if housing_service.normalize_city(profile.city) != wanted:
            continue
        if housing_service.season_for_date(profile.start_date) != season:
            continue
        if profile.user_id in blocked:
            continue
        members.append(
            CohortMember(
                user_id=profile.user_id,
                display_name=_display_name(db, profile.user_id, profile),
                is_me=profile.user_id == current_user.id,
                company=profile.company,
                school=profile.school,
                start_date=profile.start_date,
                end_date=profile.end_date,
            )
        )
    members.sort(key=lambda member: (member.start_date, member.user_id))
    posts = _cohort_posts(db, city, season, current_user.id)
    return CohortResponse(
        city=city,
        season=season,
        members=members,
        member_count=len(members),
        posts=posts,
        post_count=len(posts),
    )


@router.get("/cohorts/{city}/{season}/posts", response_model=CohortPostsResponse)
def list_cohort_posts(
    city: str,
    season: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_cohort_access(db, city, season, current_user.id)
    posts = _cohort_posts(db, city, season, current_user.id)
    return CohortPostsResponse(posts=posts, count=len(posts))


@router.post(
    "/cohorts/{city}/{season}/posts",
    response_model=CohortPostRead,
    status_code=201,
)
def create_cohort_post(
    city: str,
    season: str,
    payload: CohortPostCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    profile = _require_cohort_access(db, city, season, current_user.id)
    post = CohortPost(
        author_id=current_user.id,
        city=profile.city,
        season=season,
        title=payload.title,
        body=payload.body,
        event_date=payload.event_date,
    )
    db.add(post)
    db.commit()
    db.refresh(post)
    return CohortPostRead(
        id=post.id,
        author_id=post.author_id,
        author_name=_display_name(db, post.author_id, profile),
        is_mine=True,
        city=post.city,
        season=post.season,
        title=post.title,
        body=post.body,
        event_date=post.event_date,
        created_at=post.created_at,
    )
