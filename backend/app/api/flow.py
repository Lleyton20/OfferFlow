"""Flow Agent approval queue endpoints.

Auth required (session cookie or personal access token, like the rest of
the app) and rate-limited per user: queue builds classify postings, so the
budget blunts scripted hammering without bothering a person reviewing
cards.
"""

from dataclasses import asdict
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.job import JobPosting
from app.models.user import User
from app.rate_limit import RateLimiter
from app.schemas.flow import (
    FlowApproveResult,
    FlowDraftResult,
    FlowDraftUpdate,
    FlowQueue,
    FlowSkipRequest,
    FlowSkipResult,
)
from app.services import flow_service

router = APIRouter(prefix="/flow", tags=["flow"])

flow_limiter = RateLimiter(limit=120, window_seconds=3600)  # per user


def _job_or_404(db: Session, job_id: int) -> JobPosting:
    job = db.get(JobPosting, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.get("/queue", response_model=FlowQueue)
def queue(
    limit: int = Query(default=10, ge=1, le=25),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FlowQueue:
    """Ranked fresh, F-1-open roles awaiting the user's decision."""
    flow_limiter.check(str(current_user.id))
    cards = flow_service.build_queue(db, current_user, limit=limit)
    return FlowQueue(
        fresh_window_days=flow_service.FRESH_WINDOW_DAYS,
        generated_at=datetime.now(timezone.utc),
        skip_reasons=[
            {"value": value, "label": label} for value, label in flow_service.SKIP_REASONS
        ],
        items=[
            {
                "job": {
                    "id": card.job.id,
                    "source": card.job.source,
                    "company": card.job.company,
                    "title": card.job.title,
                    "location": card.job.location,
                    "url": card.job.url,
                    "job_type": card.job.job_type,
                    "category": card.job.category,
                    "tags": card.job.tags,
                    "posted_at": card.job.posted_at,
                    "first_seen_at": card.job.first_seen_at,
                    "sponsorship": asdict(card.sponsorship),
                },
                "score": card.score,
                "reasons": card.reasons,
                "stay_score": card.stay_score,
                "project_picks": card.project_picks,
                "projects_prompt": card.projects_prompt,
                "draft_answer": card.draft_answer,
                "draft_edited": card.draft_edited,
            }
            for card in cards
        ],
    )


@router.post("/{job_id}/approve", response_model=FlowApproveResult)
def approve(
    job_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FlowApproveResult:
    """Track the application and return the official apply link.

    Nothing is submitted to the employer; the frontend opens the link so
    the user finishes the application themselves.
    """
    flow_limiter.check(str(current_user.id))
    job = _job_or_404(db, job_id)
    application_id, already = flow_service.approve(db, current_user, job)
    return FlowApproveResult(
        application_id=application_id, apply_url=job.url, already_approved=already
    )


@router.post("/{job_id}/skip", response_model=FlowSkipResult)
def skip(
    job_id: int,
    payload: FlowSkipRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FlowSkipResult:
    """Record the skip + reason; the posting leaves the queue for good and
    similar postings are downranked."""
    flow_limiter.check(str(current_user.id))
    job = _job_or_404(db, job_id)
    try:
        flow_service.skip(db, current_user, job, payload.reason)
    except flow_service.AlreadyApprovedError:
        raise HTTPException(
            status_code=409, detail="This role was already approved and tracked."
        ) from None
    return FlowSkipResult(job_id=job.id, status="skipped", reason=payload.reason)


@router.patch("/{job_id}/draft", response_model=FlowDraftResult)
def edit_draft(
    job_id: int,
    payload: FlowDraftUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FlowDraftResult:
    """Persist the user's edited draft answer for this card."""
    flow_limiter.check(str(current_user.id))
    job = _job_or_404(db, job_id)
    try:
        flow_service.save_draft(db, current_user, job, payload.draft_text)
    except flow_service.AlreadyApprovedError:
        raise HTTPException(
            status_code=409, detail="This role was already approved and tracked."
        ) from None
    return FlowDraftResult(job_id=job.id, draft_text=payload.draft_text.strip(), draft_edited=True)
