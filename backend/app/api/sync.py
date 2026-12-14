"""Automatic sync endpoints.

All four routes authenticate through ``get_current_user``, so they accept both
the web app's session cookie and a personal access token as a bearer header —
the latter is how the extension, scripts, and webhook relays push events.

Outcomes are reported in the response body (``created`` / ``updated`` /
``merged`` / ``noop`` / ``blocked`` / ``duplicate``) rather than via status
codes: a blocked transition is a successful sync call with a refused change,
not a request error. See ``app/services/sync_service.py`` for the rules and
``docs/sync.md`` for the producer-facing contract.
"""

import hashlib

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.sync import (
    EmailSyncRequest,
    EmailSyncResponse,
    ParsedEmailRead,
    SyncEventIn,
    SyncEventRead,
    SyncEventsResponse,
    SyncImportRequest,
    SyncImportResponse,
    SyncResultRead,
)
from app.services import email_parser, sync_service
from app.services.sync_service import SyncEventData, SyncResult

router = APIRouter(prefix="/sync", tags=["sync"])


def _result_read(result: SyncResult, event: SyncEventData | None = None) -> SyncResultRead:
    application = result.application
    return SyncResultRead(
        outcome=result.outcome,
        detail=result.detail,
        application_id=result.application_id,
        company=application.company if application else (event.company if event else None),
        role=application.role if application else (event.role if event else None),
        status=application.status if application else (event.status if event else None),
        sync_event_id=result.sync_event.id if result.sync_event else None,
        prior_outcome=result.prior_outcome,
    )


@router.post("/events", response_model=SyncEventsResponse)
def post_sync_events(
    payload: list[SyncEventIn] | SyncEventIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Apply one sync event, or a batch list of them (applied in order)."""
    events = payload if isinstance(payload, list) else [payload]
    results = []
    for item in events:
        event = SyncEventData(**item.model_dump())
        results.append(
            _result_read(sync_service.apply_sync_event(db, current_user.id, event), event)
        )
    return SyncEventsResponse(results=results)


@router.post("/import", response_model=SyncImportResponse)
def post_sync_import(
    payload: SyncImportRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Import applications from CSV or JSON text through the sync engine.

    Rows are deduplicated and merged with the same rules as any other event,
    and each row's idempotency key is a content hash, so re-importing the
    same file changes nothing.
    """
    try:
        if payload.format == "csv":
            outcome = sync_service.import_csv(db, current_user.id, payload.content)
        else:
            outcome = sync_service.import_json(db, current_user.id, payload.content)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return SyncImportResponse(
        results=[_result_read(result) for result in outcome.results],
        errors=outcome.errors,
        summary=outcome.summary,
    )


@router.post("/email", response_model=EmailSyncResponse)
def post_sync_email(
    payload: EmailSyncRequest,
    dry_run: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Parse a pasted recruiting email and apply it as a sync event.

    ``?dry_run=true`` returns the parse preview without applying anything, so
    the UI can show what would happen before the user confirms.
    """
    parsed = email_parser.parse_email(payload.subject, payload.body, payload.sender)
    parse_read = ParsedEmailRead(
        event_type=parsed.event_type,
        company=parsed.company,
        role=parsed.role,
        status=parsed.status,
        deadline=parsed.deadline,
        confidence=parsed.confidence,
        matched_signals=parsed.matched_signals,
    )
    if dry_run:
        return EmailSyncResponse(parse=parse_read, result=None, dry_run=True)

    if parsed.event_type == "other":
        result = SyncResult(
            outcome="blocked",
            detail="not recognized as a recruiting status email; nothing applied",
        )
        return EmailSyncResponse(parse=parse_read, result=_result_read(result), dry_run=False)

    # Default key hashes the email itself: pasting the same email twice is a
    # duplicate no-op instead of a second application of the same fact.
    key = (
        payload.idempotency_key
        or "email:"
        + hashlib.sha256(
            f"{payload.sender or ''}\n{payload.subject}\n{payload.body}".encode()
        ).hexdigest()
    )
    event = SyncEventData(
        company=parsed.company,
        role=parsed.role,
        status=parsed.status,
        event_type=parsed.event_type,
        source="email",
        idempotency_key=key,
        deadline=parsed.deadline,
        force=payload.force,
        detail=f"parsed from email (confidence {parsed.confidence})",
    )
    result = sync_service.apply_sync_event(db, current_user.id, event)
    return EmailSyncResponse(parse=parse_read, result=_result_read(result, event), dry_run=False)


@router.get("/log", response_model=list[SyncEventRead])
def get_sync_log(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Recent sync events for the current user, newest first."""
    return sync_service.list_sync_log(db, current_user.id, limit)
