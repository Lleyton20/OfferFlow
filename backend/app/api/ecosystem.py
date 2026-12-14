"""Ecosystem hub endpoints: roadmap progress + opt-in mentorship.

Privacy rules enforced here:
- Roadmap progress is strictly the caller's own rows.
- The mentor directory lists only active, self-created profiles, and the
  only contact detail returned is the mentor's own ``contact_preference``
  text — account emails are never exposed for mentors or requesters.
- A mentor request shares the requester's display name and message with
  that one mentor; accepting/declining is the mentor's call alone.
"""

import re

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.ecosystem import MentorProfile, MentorRequest, RoadmapProgress
from app.models.user import User
from app.schemas.ecosystem import (
    EcosystemTrack,
    MentorListResponse,
    MentorProfileRead,
    MentorProfileUpsert,
    MentorRequestCreate,
    MentorRequestRead,
    MentorRequestsResponse,
    MentorRequestUpdate,
    RoadmapProgressResponse,
    RoadmapStepProgress,
    RoadmapStepUpdate,
    RoadmapStepUpdateResponse,
)

router = APIRouter(prefix="/ecosystem", tags=["ecosystem"])

# Frontend-owned slugs (roadmap/step ids in ecosystem.ts), e.g. "swe",
# "f1-visa", "dsa-foundations". Lowercase slug shape only, so junk or
# path-traversal-ish values never reach the database.
_SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _validate_slug(value: str, field: str, max_length: int) -> str:
    if len(value) > max_length or not _SLUG.match(value):
        raise HTTPException(
            status_code=422,
            detail=f"{field} must be a lowercase slug of at most {max_length} characters",
        )
    return value


# --------------------------------------------------------------------------
# Roadmap progress
# --------------------------------------------------------------------------


@router.get("/roadmap-progress", response_model=RoadmapProgressResponse)
def get_roadmap_progress(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = list(
        db.scalars(
            select(RoadmapProgress)
            .where(RoadmapProgress.user_id == current_user.id)
            .order_by(
                RoadmapProgress.roadmap_id,
                RoadmapProgress.completed_at,
                RoadmapProgress.id,
            )
        )
    )
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.roadmap_id] = counts.get(row.roadmap_id, 0) + 1
    return RoadmapProgressResponse(
        progress=[
            RoadmapStepProgress(
                roadmap_id=row.roadmap_id,
                step_id=row.step_id,
                completed_at=row.completed_at,
            )
            for row in rows
        ],
        counts=counts,
        total_completed=len(rows),
    )


@router.put(
    "/roadmap-progress/{roadmap_id}/{step_id}",
    response_model=RoadmapStepUpdateResponse,
)
def set_roadmap_step(
    roadmap_id: str,
    step_id: str,
    payload: RoadmapStepUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Mark one step complete/incomplete. Idempotent both ways: repeating
    the same call returns the same state (and the original completed_at)."""
    _validate_slug(roadmap_id, "roadmap_id", 64)
    _validate_slug(step_id, "step_id", 128)
    existing = db.scalar(
        select(RoadmapProgress).where(
            RoadmapProgress.user_id == current_user.id,
            RoadmapProgress.roadmap_id == roadmap_id,
            RoadmapProgress.step_id == step_id,
        )
    )
    if payload.completed:
        if existing is None:
            existing = RoadmapProgress(
                user_id=current_user.id, roadmap_id=roadmap_id, step_id=step_id
            )
            db.add(existing)
            db.commit()
            db.refresh(existing)
        return RoadmapStepUpdateResponse(
            roadmap_id=roadmap_id,
            step_id=step_id,
            completed=True,
            completed_at=existing.completed_at,
        )
    if existing is not None:
        db.delete(existing)
        db.commit()
    return RoadmapStepUpdateResponse(
        roadmap_id=roadmap_id, step_id=step_id, completed=False, completed_at=None
    )


# --------------------------------------------------------------------------
# Mentors
# --------------------------------------------------------------------------


def _mentor_read(profile: MentorProfile, current_user_id: int) -> MentorProfileRead:
    return MentorProfileRead(
        id=profile.id,
        display_name=profile.display_name,
        school_or_company=profile.school_or_company,
        tracks=list(profile.tracks or []),
        identities=list(profile.identities or []),
        f1_experience=profile.f1_experience,
        contact_preference=profile.contact_preference,
        bio=profile.bio,
        is_active=profile.is_active,
        is_me=profile.user_id == current_user_id,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


def _own_profile(db: Session, user_id: int) -> MentorProfile | None:
    return db.scalar(select(MentorProfile).where(MentorProfile.user_id == user_id))


@router.get("/mentors", response_model=MentorListResponse)
def list_mentors(
    track: EcosystemTrack | None = Query(default=None),
    f1_experience: bool | None = Query(default=None),
    f1: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Active opt-in mentors only. ``track`` must be a whitelisted track
    slug; ``f1_experience`` (alias ``f1``) filters on F-1 experience."""
    want_f1 = f1_experience if f1_experience is not None else f1
    profiles = list(
        db.scalars(
            select(MentorProfile)
            .where(MentorProfile.is_active.is_(True))
            .order_by(MentorProfile.created_at, MentorProfile.id)
        )
    )
    # tracks is a JSON list; filter in Python so this behaves identically
    # on SQLite and Postgres.
    if track is not None:
        profiles = [p for p in profiles if track in (p.tracks or [])]
    if want_f1 is not None:
        profiles = [p for p in profiles if p.f1_experience is want_f1]
    mentors = [_mentor_read(p, current_user.id) for p in profiles]
    return MentorListResponse(mentors=mentors, count=len(mentors))


@router.get("/mentors/me", response_model=MentorProfileRead)
def get_my_mentor_profile(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """The caller's own profile, active or not (404 if never created)."""
    profile = _own_profile(db, current_user.id)
    if profile is None:
        raise HTTPException(status_code=404, detail="No mentor profile yet")
    return _mentor_read(profile, current_user.id)


@router.post("/mentors/me", response_model=MentorProfileRead)
def upsert_my_mentor_profile(
    payload: MentorProfileUpsert,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create (201) or update (200) the caller's mentor profile. Posting
    again after deactivating reactivates it unless is_active=false."""
    profile = _own_profile(db, current_user.id)
    created = profile is None
    if profile is None:
        profile = MentorProfile(user_id=current_user.id)
        db.add(profile)
    profile.display_name = payload.display_name
    profile.school_or_company = payload.school_or_company
    profile.tracks = list(payload.tracks)
    profile.identities = list(payload.identities)
    profile.f1_experience = payload.f1_experience
    profile.contact_preference = payload.contact_preference
    profile.bio = payload.bio
    profile.is_active = payload.is_active
    db.commit()
    db.refresh(profile)
    response.status_code = 201 if created else 200
    return _mentor_read(profile, current_user.id)


@router.delete("/mentors/me", response_model=MentorProfileRead)
def deactivate_my_mentor_profile(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Opt out of the directory. The profile and its requests are kept so
    rejoining later (POST /mentors/me) restores them."""
    profile = _own_profile(db, current_user.id)
    if profile is None:
        raise HTTPException(status_code=404, detail="No mentor profile yet")
    profile.is_active = False
    db.commit()
    db.refresh(profile)
    return _mentor_read(profile, current_user.id)


# --------------------------------------------------------------------------
# Mentor requests
# --------------------------------------------------------------------------


def _request_read(db: Session, request: MentorRequest, current_user_id: int) -> MentorRequestRead:
    profile = request.mentor_profile
    requester = db.get(User, request.requester_id)
    return MentorRequestRead(
        id=request.id,
        mentor_profile_id=request.mentor_profile_id,
        mentor_display_name=profile.display_name if profile else "",
        requester_name=(requester.full_name or "").strip() if requester else "",
        direction="sent" if request.requester_id == current_user_id else "received",
        message=request.message,
        status=request.status,
        created_at=request.created_at,
        updated_at=request.updated_at,
    )


@router.post("/mentors/{mentor_id}/request", response_model=MentorRequestRead, status_code=201)
def request_mentor(
    mentor_id: int,
    payload: MentorRequestCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    profile = db.get(MentorProfile, mentor_id)
    if profile is None or not profile.is_active:
        raise HTTPException(status_code=404, detail="Mentor not found")
    if profile.user_id == current_user.id:
        raise HTTPException(
            status_code=400, detail="You cannot send a mentorship request to yourself"
        )
    pending = db.scalar(
        select(MentorRequest).where(
            MentorRequest.requester_id == current_user.id,
            MentorRequest.mentor_profile_id == mentor_id,
            MentorRequest.status == "pending",
        )
    )
    if pending is not None:
        raise HTTPException(
            status_code=409,
            detail="You already have a pending request to this mentor",
        )
    request = MentorRequest(
        requester_id=current_user.id,
        mentor_profile_id=mentor_id,
        message=payload.message,
        status="pending",
    )
    db.add(request)
    db.commit()
    db.refresh(request)
    return _request_read(db, request, current_user.id)


@router.get("/mentor-requests", response_model=MentorRequestsResponse)
def list_mentor_requests(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Requests the caller sent, and requests received as a mentor."""
    sent = list(
        db.scalars(
            select(MentorRequest)
            .where(MentorRequest.requester_id == current_user.id)
            .order_by(MentorRequest.created_at.desc(), MentorRequest.id.desc())
        )
    )
    own = _own_profile(db, current_user.id)
    received: list[MentorRequest] = []
    if own is not None:
        received = list(
            db.scalars(
                select(MentorRequest)
                .where(MentorRequest.mentor_profile_id == own.id)
                .order_by(MentorRequest.created_at.desc(), MentorRequest.id.desc())
            )
        )
    return MentorRequestsResponse(
        sent=[_request_read(db, r, current_user.id) for r in sent],
        received=[_request_read(db, r, current_user.id) for r in received],
    )


@router.patch("/mentor-requests/{request_id}", response_model=MentorRequestRead)
def update_mentor_request(
    request_id: int,
    payload: MentorRequestUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Mentor accepts/declines a request addressed to them. Repeating the
    same decision is a no-op; reversing a decision is a 409."""
    request = db.get(MentorRequest, request_id)
    if request is None:
        raise HTTPException(status_code=404, detail="Mentor request not found")
    profile = request.mentor_profile
    if profile is None or profile.user_id != current_user.id:
        raise HTTPException(
            status_code=403, detail="Only the mentor can accept or decline this request"
        )
    if request.status != "pending":
        if request.status == payload.status:
            return _request_read(db, request, current_user.id)
        raise HTTPException(status_code=409, detail=f"This request was already {request.status}")
    request.status = payload.status
    db.commit()
    db.refresh(request)
    return _request_read(db, request, current_user.id)
