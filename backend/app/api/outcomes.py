"""Outcomes Wall endpoints.

The wall itself is public (no auth, rate-limited per IP) so the landing
page can show real wins. Posting, editing, deleting, and flagging need
an account: wins are opt-in, and flagging requires a signed-in user so
one anonymous script can't hide the whole wall.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.outcomes import OutcomeWin
from app.models.user import User
from app.rate_limit import RateLimiter, client_ip
from app.schemas.outcomes import (
    OutcomeFlagRequest,
    OutcomeFlagResult,
    OutcomeListResponse,
    OutcomeWinMine,
    OutcomeWinPublic,
    OutcomeWinWrite,
)
from app.services import outcomes_service
from app.services.outcomes_service import OutcomeError

router = APIRouter(prefix="/outcomes", tags=["outcomes"])

public_limiter = RateLimiter(limit=120, window_seconds=3600)  # per IP
write_limiter = RateLimiter(limit=30, window_seconds=3600)  # per user


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except OutcomeError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error


def _public(win: OutcomeWin) -> OutcomeWinPublic:
    return OutcomeWinPublic(
        id=win.id,
        display_name=None if win.is_anonymous else win.display_name,
        is_anonymous=win.is_anonymous,
        school=win.school,
        company=win.company,
        role=win.role,
        season=win.season,
        outcome_type=win.outcome_type,
        note=win.note,
        created_at=win.created_at,
    )


def _mine(win: OutcomeWin) -> OutcomeWinMine:
    return OutcomeWinMine(**_public(win).model_dump(), status=win.status, updated_at=win.updated_at)


@router.get("", response_model=OutcomeListResponse)
def list_outcomes(
    request: Request,
    limit: int = Query(default=60, ge=1, le=100),
    db: Session = Depends(get_db),
) -> OutcomeListResponse:
    """Public wall: approved + visible wins only, newest first."""
    public_limiter.check(client_ip(request))
    items = [_public(win) for win in outcomes_service.list_public(db, limit=limit)]
    return OutcomeListResponse(items=items, count=len(items))


@router.get("/mine", response_model=list[OutcomeWinMine])
def my_outcomes(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[OutcomeWinMine]:
    """The signed-in user's own wins, including flagged/hidden ones."""
    return [_mine(win) for win in outcomes_service.list_mine(db, current_user)]


@router.post("", response_model=OutcomeWinMine, status_code=201)
def create_outcome(
    payload: OutcomeWinWrite,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> OutcomeWinMine:
    """Share a win on the public wall (opt-in; visible immediately)."""
    write_limiter.check(str(current_user.id))
    return _mine(_call(outcomes_service.create, db, current_user, payload))


@router.patch("/{win_id}", response_model=OutcomeWinMine)
def update_outcome(
    win_id: int,
    payload: OutcomeWinWrite,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> OutcomeWinMine:
    """Edit your own win. Editing never clears a moderation flag."""
    write_limiter.check(str(current_user.id))
    return _mine(_call(outcomes_service.update, db, current_user, win_id, payload))


@router.delete("/{win_id}", status_code=204)
def delete_outcome(
    win_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    """Delete your own win."""
    write_limiter.check(str(current_user.id))
    _call(outcomes_service.delete, db, current_user, win_id)


@router.post("/{win_id}/flag", response_model=OutcomeFlagResult)
def flag_outcome(
    win_id: int,
    payload: OutcomeFlagRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> OutcomeFlagResult:
    """Report a win. One flag hides it pending moderator review."""
    write_limiter.check(str(current_user.id))
    win = _call(outcomes_service.flag, db, current_user, win_id, payload.reason)
    return OutcomeFlagResult(id=win.id, status="flagged")
