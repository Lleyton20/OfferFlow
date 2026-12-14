"""Gmail connector endpoints (see docs/gmail-sync.md).

Env-gated: until the Google OAuth variables are set, status reports
``configured: false`` and connect/sync answer 503 — the rest of OfferFlow
is unaffected. Disconnect always works so a user can delete stored tokens
even after the operator removes the configuration.

The callback is a top-level browser redirect from Google, so it
authenticates with the session cookie (SameSite=None+Secure in production,
Lax locally — both are sent on a top-level GET) plus the signed state
token and its HttpOnly nonce cookie. It answers with a redirect back to
the frontend Sync page carrying only a coarse ``?gmail=`` result code —
never a token, code, or error detail.
"""

import logging
import os
from typing import Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.sync import (
    GmailConnectRead,
    GmailDisconnectRead,
    GmailStatusRead,
    GmailSyncRead,
)
from app.services import gmail_service
from app.services.gmail_service import (
    GmailApiError,
    GmailAuthError,
    GmailNotConfigured,
    GmailNotConnected,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/sync/gmail", tags=["sync"])

IS_PRODUCTION = os.getenv("ENV", "development") == "production"
_COOKIE_SAMESITE: Literal["lax", "none"] = "none" if IS_PRODUCTION else "lax"


def _status(db: Session, user_id: int) -> GmailStatusRead:
    connection = gmail_service.get_connection(db, user_id)
    return GmailStatusRead(
        configured=gmail_service.is_configured(),
        connected=connection is not None,
        email_address=connection.email_address if connection else None,
        last_synced_at=connection.last_synced_at if connection else None,
        last_sync_counts=connection.last_sync_counts if connection else None,
        last_sync_error=connection.last_sync_error if connection else None,
    )


def _frontend_sync_url(result: str) -> str:
    frontend = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")
    return f"{frontend}/sync?{urlencode({'gmail': result})}"


@router.get("/status", response_model=GmailStatusRead)
def gmail_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Connector state for the Sync page card (never includes tokens)."""
    return _status(db, current_user.id)


@router.get("/connect", response_model=GmailConnectRead)
def gmail_connect(
    current_user: User = Depends(get_current_user),
):
    """Start the OAuth flow: returns Google's authorization URL.

    The frontend navigates the browser there; Google redirects back to
    ``/sync/gmail/callback``. The state nonce is also set as an HttpOnly
    cookie for the callback's double-submit CSRF check.
    """
    try:
        authorization_url, nonce = gmail_service.build_authorization_url(current_user.id)
    except GmailNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    # Build the JSON response manually so the state cookie rides along.
    json_response = JSONResponse(
        content=GmailConnectRead(authorization_url=authorization_url).model_dump()
    )
    json_response.set_cookie(
        key=gmail_service.STATE_COOKIE_NAME,
        value=nonce,
        max_age=600,
        httponly=True,
        samesite=_COOKIE_SAMESITE,
        secure=IS_PRODUCTION,
        path="/sync/gmail",
    )
    return json_response


@router.get("/callback")
def gmail_callback(
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    state_cookie: str | None = Cookie(default=None, alias=gmail_service.STATE_COOKIE_NAME),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Finish the OAuth flow and redirect back to the Sync page."""
    if not gmail_service.is_configured():
        raise HTTPException(status_code=503, detail="Gmail sync is not configured on this server")
    result = "connected"
    if error or not code or not state:
        # User declined at Google, or the redirect is malformed.
        result = "cancelled" if error == "access_denied" else "error"
    elif not gmail_service.validate_state(state, state_cookie, current_user.id):
        logger.warning("Gmail callback state validation failed for user %s", current_user.id)
        result = "error"
    else:
        try:
            gmail_service.complete_connection(db, current_user.id, code)
        except (GmailApiError, GmailAuthError) as exc:
            logger.warning("Gmail connect failed for user %s: %s", current_user.id, exc)
            result = "error"
    response = RedirectResponse(url=_frontend_sync_url(result), status_code=303)
    response.delete_cookie(
        key=gmail_service.STATE_COOKIE_NAME,
        path="/sync/gmail",
        samesite=_COOKIE_SAMESITE,
        secure=IS_PRODUCTION,
        httponly=True,
    )
    return response


@router.post("/sync", response_model=GmailSyncRead)
def gmail_sync_now(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Manual "Sync now": incremental History API sync (bounded search on
    first run or after the history cursor expires)."""
    try:
        summary = gmail_service.sync_connection(db, current_user.id)
    except GmailNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except GmailNotConnected as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (GmailAuthError, GmailApiError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return GmailSyncRead(status=_status(db, current_user.id), counts=summary.as_dict())


@router.delete("/connection", response_model=GmailDisconnectRead)
def gmail_disconnect(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Revoke the Google grant (best effort) and delete stored tokens."""
    disconnected = gmail_service.disconnect(db, current_user.id)
    return GmailDisconnectRead(disconnected=disconnected)
