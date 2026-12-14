"""Intelligence endpoints (Phases 4-6): visa news, live openings, opportunities.

All endpoints require authentication, matching /jobs. Registration in
main.py (``app.include_router(intelligence_router)``) and the polling
scheduler loop are wired separately; see live_service's module docstring
for the polling design (LIVE_POLL_SECONDS, default 60, exponential backoff).
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.intelligence import AlertRule, Opportunity
from app.models.user import User
from app.schemas.intelligence import (
    AlertRuleCreate,
    AlertRuleListResponse,
    AlertRuleRead,
    AlertRuleUpdate,
    LiveListResponse,
    LiveStats,
    NewsListResponse,
    NewsRefreshResponse,
    OpportunityListResponse,
    OpportunitySeedResponse,
)
from app.services import intelligence_service, live_service

router = APIRouter(prefix="/intelligence", tags=["intelligence"])


# --- Visa / policy news ------------------------------------------------------


@router.get("/news", response_model=NewsListResponse)
def list_news(
    category: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    try:
        items = intelligence_service.list_news(db, category=category, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"items": items, "count": len(items)}


@router.post("/news/refresh", response_model=NewsRefreshResponse)
def refresh_news(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Pull the Federal Register now (the scheduler normally does this)."""
    stats = intelligence_service.refresh_news(db)
    return {
        "fetched": stats.fetched,
        "added": stats.added,
        "updated": stats.updated,
        "skipped": stats.skipped,
        "errors": stats.errors,
    }


# --- Live openings -----------------------------------------------------------


@router.get("/live", response_model=LiveListResponse)
def list_live(
    track: str | None = Query(default=None),
    f1_open: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    try:
        items = live_service.list_live(db, track=track, f1_open=f1_open, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"items": items, "count": len(items), "window_days": live_service.LIVE_WINDOW_DAYS}


@router.get("/live/stream")
def stream_live(
    since_id: int | None = Query(default=None, ge=0),
    poll_seconds: float = Query(default=15.0, ge=0.05, le=60.0),
    max_duration: float | None = Query(default=None, gt=0, le=3600.0),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """SSE: ``ready`` frame, then ``opening`` frames for new postings and
    ``heartbeat`` frames each quiet poll cycle. Reconnect with
    ``since_id`` = last opening id received. ``max_duration`` (seconds)
    bounds the stream; omit it to stream until disconnect."""
    return StreamingResponse(
        live_service.stream_live_events(
            db,
            since_id=since_id,
            poll_seconds=poll_seconds,
            max_duration_seconds=max_duration,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/stats", response_model=LiveStats)
def live_stats(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return live_service.live_stats(db)


# --- Alert rules -------------------------------------------------------------


def _own_rule(db: Session, user_id: int, rule_id: int) -> AlertRule:
    rule = db.scalar(select(AlertRule).where(AlertRule.id == rule_id, AlertRule.user_id == user_id))
    if rule is None:
        raise HTTPException(status_code=404, detail="Alert rule not found")
    return rule


@router.get("/alerts", response_model=AlertRuleListResponse)
def list_alerts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items = list(
        db.scalars(
            select(AlertRule)
            .where(AlertRule.user_id == current_user.id)
            .order_by(AlertRule.created_at, AlertRule.id)
        )
    )
    return {"items": items, "count": len(items)}


@router.post("/alerts", response_model=AlertRuleRead, status_code=201)
def create_alert(
    payload: AlertRuleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rule = AlertRule(user_id=current_user.id, **payload.model_dump())
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


@router.patch("/alerts/{rule_id}", response_model=AlertRuleRead)
def update_alert(
    rule_id: int,
    payload: AlertRuleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rule = _own_rule(db, current_user.id, rule_id)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(rule, key, value)
    db.commit()
    db.refresh(rule)
    return rule


@router.delete("/alerts/{rule_id}", status_code=204)
def delete_alert(
    rule_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rule = _own_rule(db, current_user.id, rule_id)
    db.delete(rule)
    db.commit()


# --- Opportunities -----------------------------------------------------------


@router.get("/opportunities", response_model=OpportunityListResponse)
def list_opportunities(
    kind: str | None = Query(default=None),
    f1: bool | None = Query(default=None),
    hbcu: bool | None = Query(default=None),
    track: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    if kind is not None and kind not in ("scholarship", "fellowship", "hackathon"):
        raise HTTPException(
            status_code=422,
            detail="Unknown kind. Valid: scholarship, fellowship, hackathon",
        )
    if track is not None:
        try:
            track = live_service.normalize_track(track)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    # First read seeds the curated catalog so the feed is never empty just
    # because a deploy step was skipped; seeding is idempotent.
    if not db.scalar(select(func.count()).select_from(Opportunity)):
        intelligence_service.seed_opportunities(db)
    items = intelligence_service.list_opportunities(db, kind=kind, f1=f1, hbcu=hbcu, track=track)
    return {"items": items, "count": len(items)}


@router.post("/opportunities/seed", response_model=OpportunitySeedResponse)
def seed_opportunities(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return intelligence_service.seed_opportunities(db)
