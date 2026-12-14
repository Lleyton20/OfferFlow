"""WhatsApp Cloud API endpoints.

- GET  /whatsapp/webhook — Meta's verification handshake.
- POST /whatsapp/webhook — inbound messages (opt-in YES / opt-out STOP),
  signature-checked when WHATSAPP_APP_SECRET is set.
- GET  /whatsapp/status  — the caller's own opt-in state plus whether
  sending is actually configured, so the UI never overpromises.

Setup steps for the account owner live in docs/whatsapp-live.md.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.user import User
from app.services import notification_service, whatsapp_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/whatsapp", tags=["whatsapp"])


@router.get("/webhook")
def verify_webhook(
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
):
    expected = whatsapp_service.verify_token()
    if hub_mode == "subscribe" and expected and hub_verify_token == expected:
        return PlainTextResponse(hub_challenge or "")
    raise HTTPException(status_code=403, detail="Verification failed")


@router.post("/webhook")
async def receive_webhook(request: Request, db: Session = Depends(get_db)):
    raw = await request.body()
    if not whatsapp_service.verify_webhook_signature(
        raw, request.headers.get("x-hub-signature-256")
    ):
        raise HTTPException(status_code=403, detail="Invalid signature")
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON") from None
    result = whatsapp_service.handle_inbound_payload(db, payload)
    if result.handled or result.ignored:
        logger.info(
            "WhatsApp inbound: handled=%d verified=%d opted_out=%d ignored=%d",
            result.handled,
            result.verified,
            result.opted_out,
            result.ignored,
        )
    # Meta expects a fast 200 even for payloads we don't act on.
    return {"status": "ok"}


@router.get("/status")
def whatsapp_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    prefs = notification_service.preferences_read(db, current_user)
    return {
        "configured": whatsapp_service.is_configured(),
        "sending_live": whatsapp_service.is_configured(),
        "whatsapp_enabled": prefs.whatsapp_enabled,
        "opt_in_status": prefs.whatsapp_opt_in_status,
        "phone_number": prefs.phone_number,
    }
