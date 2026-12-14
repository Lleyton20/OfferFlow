"""Truth Engine endpoints (Phase 9): opt-in anonymized outcome sharing.

- Consent is explicit and revocable: PUT /truth/consent with
  ``opted_in=false`` deletes the user's derived events immediately.
- Company statistics are k-anonymous (suppressed below 5 distinct
  contributors) and never include seeded sample rows unless
  ``include_sample=true`` is passed for the demo page.
- No response contains a user id, email, name, contributor hash, or
  source application id.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.truth import (
    CompanySearchResponse,
    CompanyStatsRead,
    MyContributionRead,
    TruthConsentRead,
    TruthConsentUpdate,
    TruthRefreshResponse,
    TruthTrack,
)
from app.services import truth_service

router = APIRouter(prefix="/truth", tags=["truth"])


def _consent_read(db: Session, user: User) -> TruthConsentRead:
    consent = truth_service.get_consent(db, user.id)
    contribution = truth_service.my_contribution(db, user)
    if consent is None:
        return TruthConsentRead(
            opted_in=False,
            share_school_type=False,
            share_f1=False,
            school_type=None,
            f1=None,
            outcomes_contributed=0,
            updated_at=None,
        )
    return TruthConsentRead(
        opted_in=consent.opted_in,
        share_school_type=consent.share_school_type,
        share_f1=consent.share_f1,
        school_type=consent.school_type,
        f1=consent.f1,
        outcomes_contributed=contribution["outcomes_contributed"],
        updated_at=consent.updated_at,
    )


@router.get("/consent", response_model=TruthConsentRead)
def get_consent(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """The caller's sharing choices. Defaults (never opted in) without
    creating a row."""
    return _consent_read(db, current_user)


@router.put("/consent", response_model=TruthConsentRead)
def put_consent(
    payload: TruthConsentUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Set sharing choices and apply them now: opting in derives anonymized
    events from the caller's applications; opting out deletes them."""
    truth_service.set_consent(
        db,
        current_user,
        opted_in=payload.opted_in,
        share_school_type=payload.share_school_type,
        share_f1=payload.share_f1,
        school_type=payload.school_type,
        f1=payload.f1,
    )
    return _consent_read(db, current_user)


@router.post("/refresh", response_model=TruthRefreshResponse)
def refresh(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Re-derive the caller's events from their current applications.
    Idempotent. Requires opt-in consent."""
    consent = truth_service.get_consent(db, current_user.id)
    if consent is None or not consent.opted_in:
        raise HTTPException(
            status_code=403,
            detail="Opt in to Truth Engine sharing before refreshing outcomes.",
        )
    result = truth_service.refresh_user_events(db, current_user, consent)
    db.commit()
    return TruthRefreshResponse(opted_in=True, **result)


@router.get("/my-contribution", response_model=MyContributionRead)
def my_contribution(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Give-to-get state: opted in, how many outcomes contributed, and
    whether company statistics are unlocked for this user."""
    return MyContributionRead(**truth_service.my_contribution(db, current_user))


@router.get("/search", response_model=CompanySearchResponse)
def search_companies(
    q: str = Query(default="", max_length=200),
    include_sample: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Companies with outcome data matching ``q`` (empty lists all).
    Companies below the k-anonymity threshold are flagged ``suppressed``
    with no counts shown."""
    results = truth_service.search_companies(db, q, include_sample=include_sample, limit=limit)
    return CompanySearchResponse(results=results, count=len(results))


@router.get("/company/{company}", response_model=CompanyStatsRead)
def company_stats(
    company: str,
    include_sample: bool = Query(default=False),
    season: str | None = Query(default=None, max_length=20),
    track: TruthTrack | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """K-anonymous outcome statistics for one company (display name or
    normalized key). Unknown and below-threshold companies return the
    same suppressed shape."""
    return CompanyStatsRead(
        **truth_service.company_stats(
            db, company, include_sample=include_sample, season=season, track=track
        )
    )
