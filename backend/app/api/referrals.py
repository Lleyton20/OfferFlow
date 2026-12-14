"""Referral chain + CPT employer database endpoints (v1).

- Referral board: employees/alums pledge referral slots at a company;
  others request one. A slot is consumed on accept, never by a pending
  ask, and accepts can never exceed the pledged total. Only display
  names are exposed — no emails, no user ids.
- CPT database: opt-in, anonymized employer reports, pooled per company
  and k-anonymous (suppressed below 5 distinct contributors; the OPT
  subgroup is suppressed on its own count).
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.referrals import (
    CptCompanyRead,
    CptReportCreate,
    CptReportRead,
    CptSearchResponse,
    PledgeCreate,
    PledgeListResponse,
    PledgeRead,
    ReferralRequestCreate,
    ReferralRequestRead,
    ReferralRequestsResponse,
    ReferralRespond,
)
from app.services import referral_service
from app.services.referral_service import ReferralError

router = APIRouter(prefix="/referrals", tags=["referrals"])


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ReferralError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error


@router.get("/pledges", response_model=PledgeListResponse)
def list_pledges(
    company: str | None = Query(default=None, max_length=200),
    include_full: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Active pledges with slots remaining (``include_full=true`` also
    shows exhausted ones), optionally filtered by company. Pledgers are
    shown by display name only."""
    results = referral_service.list_pledges(
        db, current_user, company=company, include_full=include_full, limit=limit
    )
    return PledgeListResponse(results=results, count=len(results))


@router.post("/pledges", response_model=PledgeRead, status_code=201)
def create_pledge(
    payload: PledgeCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Pledge referral slots at a company."""
    return _call(
        referral_service.create_pledge,
        db,
        current_user,
        company=payload.company,
        role_area=payload.role_area,
        slots_total=payload.slots_total,
        notes=payload.notes,
    )


@router.delete("/pledges/{pledge_id}", status_code=204)
def delete_pledge(
    pledge_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Deactivate your own pledge (request history is kept)."""
    _call(referral_service.delete_pledge, db, current_user, pledge_id)
    return Response(status_code=204)


@router.post("/pledges/{pledge_id}/request", response_model=ReferralRequestRead, status_code=201)
def create_request(
    pledge_id: int,
    payload: ReferralRequestCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Request a referral against a pledge. Pending asks don't consume a
    slot; the pledger's accept does."""
    return _call(
        referral_service.create_request,
        db,
        current_user,
        pledge_id,
        message=payload.message,
        resume_url=payload.resume_url,
    )


@router.get("/requests", response_model=ReferralRequestsResponse)
def list_requests(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Your sent requests and requests received on your pledges."""
    return ReferralRequestsResponse(**referral_service.list_requests(db, current_user))


@router.patch("/requests/{request_id}", response_model=ReferralRequestRead)
def respond_to_request(
    request_id: int,
    payload: ReferralRespond,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Pledger-only response: accepted / declined / completed. Accepting
    consumes a slot and fails with 409 when none remain."""
    return _call(
        referral_service.respond_to_request,
        db,
        current_user,
        request_id,
        status=payload.status,
    )


@router.post("/cpt-reports", response_model=CptReportRead)
def create_cpt_report(
    payload: CptReportCreate,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Opt-in anonymized report: did this employer accept CPT (and OPT)?
    One report per person per company per season — reporting again
    updates it (200) instead of adding a second vote (201 when new)."""
    result, created = _call(
        referral_service.record_cpt_report,
        db,
        current_user,
        company=payload.company,
        cpt_accepted=payload.cpt_accepted,
        opt_accepted=payload.opt_accepted,
        season=payload.season,
        school_type=payload.school_type,
    )
    response.status_code = 201 if created else 200
    return result


# Declared before /cpt/{company} so "search" is never read as a company.
@router.get("/cpt/search", response_model=CptSearchResponse)
def search_cpt(
    q: str = Query(default="", max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Companies with CPT reports matching ``q`` (empty lists all).
    Below-threshold companies are flagged ``suppressed`` with no counts."""
    results = referral_service.search_cpt_companies(db, q, limit=limit)
    return CptSearchResponse(results=results, count=len(results))


@router.get("/cpt/{company}", response_model=CptCompanyRead)
def cpt_company(
    company: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Pooled CPT/OPT acceptance for one company (display name or
    normalized key). Unknown and below-threshold companies return the
    same suppressed shape."""
    return CptCompanyRead(**referral_service.cpt_company_stats(db, company))
