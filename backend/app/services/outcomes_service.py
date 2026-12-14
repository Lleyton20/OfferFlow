"""Outcomes Wall logic: opt-in public wins with flag-based moderation.

Posts are visible as soon as their owner shares them (that opt-in is the
approval). One flag from another signed-in user hides a post pending
review — see docs/outcomes-wall.md for the review steps. Nothing here
reads a user's tracked applications; a win exists only if its owner
typed it in.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.outcomes import OutcomeWin
from app.models.user import User
from app.schemas.outcomes import OutcomeWinWrite


class OutcomeError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _apply(win: OutcomeWin, payload: OutcomeWinWrite) -> None:
    win.display_name = payload.display_name
    win.is_anonymous = payload.is_anonymous
    win.school = payload.school
    win.company = payload.company
    win.role = payload.role
    win.season = payload.season
    win.outcome_type = payload.outcome_type
    win.note = payload.note


def list_public(db: Session, limit: int = 60) -> list[OutcomeWin]:
    """Approved + visible wins, newest first. Flagged and hidden rows
    never leave the database through this query."""
    stmt = (
        select(OutcomeWin)
        .where(OutcomeWin.status == "visible")
        .order_by(OutcomeWin.created_at.desc(), OutcomeWin.id.desc())
        .limit(limit)
    )
    return list(db.scalars(stmt))


def list_mine(db: Session, user: User) -> list[OutcomeWin]:
    stmt = (
        select(OutcomeWin)
        .where(OutcomeWin.user_id == user.id)
        .order_by(OutcomeWin.created_at.desc(), OutcomeWin.id.desc())
    )
    return list(db.scalars(stmt))


def create(db: Session, user: User, payload: OutcomeWinWrite) -> OutcomeWin:
    if user.is_demo:
        # The demo account is shared sample data; its posts would look
        # like real wins on a public wall.
        raise OutcomeError(
            403, "Demo accounts can't post to the wall. Create a free account to share a win."
        )
    win = OutcomeWin(user_id=user.id, status="visible")
    _apply(win, payload)
    db.add(win)
    db.commit()
    db.refresh(win)
    return win


def _own_or_404(db: Session, user: User, win_id: int) -> OutcomeWin:
    win = db.get(OutcomeWin, win_id)
    if win is None or win.user_id != user.id:
        # Same 404 whether it is missing or someone else's.
        raise OutcomeError(404, "Win not found")
    return win


def update(db: Session, user: User, win_id: int, payload: OutcomeWinWrite) -> OutcomeWin:
    win = _own_or_404(db, user, win_id)
    _apply(win, payload)
    # Editing does not clear a flag: a flagged/hidden post stays off the
    # wall until a moderator restores it, so flagging can't be undone by
    # tweaking the text.
    db.commit()
    db.refresh(win)
    return win


def delete(db: Session, user: User, win_id: int) -> None:
    win = _own_or_404(db, user, win_id)
    db.delete(win)
    db.commit()


def flag(db: Session, user: User, win_id: int, reason: str | None) -> OutcomeWin:
    win = db.get(OutcomeWin, win_id)
    if win is None or win.status != "visible":
        raise OutcomeError(404, "Win not found")
    if win.user_id == user.id:
        raise OutcomeError(400, "You can't flag your own win — edit or delete it instead.")
    win.status = "flagged"
    win.flag_count += 1
    win.flag_reason = reason
    db.commit()
    db.refresh(win)
    return win
