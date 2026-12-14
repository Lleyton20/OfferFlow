"""WhatsApp Cloud API (Meta) delivery for the OfferFlow companion.

Real integration, env-gated. Sending is live only when WHATSAPP_TOKEN and
WHATSAPP_PHONE_NUMBER_ID are set (see docs/whatsapp-live.md for the Meta
app setup the account owner must do). Without them every send is a no-op
that reports ``configured: False`` — the app never claims a message was
sent that was not.

Flow:
- Opt-in: a user saves WhatsApp preferences with a phone number (status
  ``pending``) and we send the opt-in template. When they reply YES (or
  send any first message from that number), the webhook marks them
  ``verified``. Replying STOP opts them back out immediately.
- Daily digest: ``send_daily_digests`` mirrors the email digest picks for
  verified users who kept the new-matches category on.
- Flow alerts: ``send_flow_alerts`` tells verified users their Flow Agent
  approval queue has roles waiting, so approvals happen in hours, not
  days. The agent still never auto-submits; the message links to /flow.

All sends are Meta *template* messages — the only kind allowed outside a
24-hour customer-service window — with names configurable via env so
renaming a template in Meta Business Manager is a config change.
"""

import hashlib
import hmac
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.notifications import NotificationPreference
from app.models.user import User

logger = logging.getLogger(__name__)

GRAPH_API_BASE = "https://graph.facebook.com/v21.0"

OPT_IN_KEYWORDS = {"yes", "start", "opt in", "opt-in", "subscribe"}
OPT_OUT_KEYWORDS = {"stop", "unsubscribe", "opt out", "opt-out", "cancel"}


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def is_configured() -> bool:
    """True when the Meta credentials needed to send are present."""
    return bool(_env("WHATSAPP_TOKEN") and _env("WHATSAPP_PHONE_NUMBER_ID"))


def verify_token() -> str:
    return _env("WHATSAPP_VERIFY_TOKEN")


def _template(name_env: str, default: str) -> str:
    return _env(name_env, default)


def _language() -> str:
    return _env("WHATSAPP_TEMPLATE_LANG", "en_US")


@dataclass
class SendResult:
    sent: bool
    configured: bool
    detail: str = ""


def _post_message(payload: dict) -> SendResult:
    if not is_configured():
        return SendResult(sent=False, configured=False, detail="WhatsApp is not configured")
    url = f"{GRAPH_API_BASE}/{_env('WHATSAPP_PHONE_NUMBER_ID')}/messages"
    try:
        response = httpx.post(
            url,
            json=payload,
            headers={"Authorization": f"Bearer {_env('WHATSAPP_TOKEN')}"},
            timeout=30,
        )
    except httpx.HTTPError as exc:
        logger.warning("WhatsApp send failed (network): %s", exc)
        return SendResult(sent=False, configured=True, detail="Network error calling Meta")
    if response.status_code >= 400:
        logger.warning("WhatsApp send failed (%s): %s", response.status_code, response.text[:300])
        return SendResult(
            sent=False, configured=True, detail=f"Meta returned {response.status_code}"
        )
    return SendResult(sent=True, configured=True)


def send_template(
    phone_number: str, template: str, parameters: list[str] | None = None
) -> SendResult:
    """Sends one approved template message. ``parameters`` fill the
    template's {{1}}, {{2}}, ... body placeholders in order."""
    components = []
    if parameters:
        components.append(
            {
                "type": "body",
                "parameters": [{"type": "text", "text": str(p)} for p in parameters],
            }
        )
    return _post_message(
        {
            "messaging_product": "whatsapp",
            "to": phone_number.lstrip("+"),
            "type": "template",
            "template": {
                "name": template,
                "language": {"code": _language()},
                "components": components,
            },
        }
    )


def send_opt_in_confirmation(phone_number: str, first_name: str) -> SendResult:
    """The first message after a user opts in on the web: asks them to
    reply YES, which the webhook treats as verification."""
    return send_template(
        phone_number,
        _template("WHATSAPP_TEMPLATE_OPT_IN", "offerflow_opt_in"),
        [first_name],
    )


def send_daily_digests(db: Session, app_url: str, max_items: int = 5) -> dict:
    """WhatsApp version of the email digest, for verified users only.

    Uses the same recommendation engine as the email digest so both
    channels agree about what counts as a match. Template parameters:
    {{1}} first name, {{2}} match count, {{3}} top match line, {{4}} URL.
    """
    from app.services import job_service

    stats = {"sent": 0, "skipped": 0, "configured": is_configured()}
    if not is_configured():
        return stats

    prefs_rows = db.scalars(
        select(NotificationPreference).where(
            NotificationPreference.whatsapp_enabled.is_(True),
            NotificationPreference.whatsapp_opt_in_status == "verified",
            NotificationPreference.phone_number.is_not(None),
        )
    )
    for prefs in prefs_rows:
        if not prefs.category_new_matches:
            stats["skipped"] += 1
            continue
        user = db.get(User, prefs.user_id)
        if user is None:
            stats["skipped"] += 1
            continue
        picks = job_service.recommend(db, user, limit=max_items)
        if not picks:
            stats["skipped"] += 1
            continue
        top = picks[0].job
        first_name = (user.full_name or "there").split(" ")[0]
        result = send_template(
            prefs.phone_number or "",
            _template("WHATSAPP_TEMPLATE_DIGEST", "offerflow_daily_digest"),
            [
                first_name,
                str(len(picks)),
                f"{top.title} at {top.company}",
                f"{app_url.rstrip('/')}/discover",
            ],
        )
        if result.sent:
            stats["sent"] += 1
            # Reuse the email digest timestamp: one "last digest" per user
            # keeps the two channels from double-counting freshness.
            user.last_digest_at = datetime.now(timezone.utc)
        else:
            stats["skipped"] += 1
    db.commit()
    return stats


def send_flow_alerts(db: Session, app_url: str) -> dict:
    """Alerts verified users when their Flow approval queue is non-empty.

    Template parameters: {{1}} first name, {{2}} pending count, {{3}} URL.
    """
    from app.services import flow_service

    stats = {"sent": 0, "skipped": 0, "configured": is_configured()}
    if not is_configured():
        return stats

    prefs_rows = db.scalars(
        select(NotificationPreference).where(
            NotificationPreference.whatsapp_enabled.is_(True),
            NotificationPreference.whatsapp_opt_in_status == "verified",
            NotificationPreference.phone_number.is_not(None),
        )
    )
    for prefs in prefs_rows:
        user = db.get(User, prefs.user_id)
        if user is None:
            stats["skipped"] += 1
            continue
        queue = flow_service.build_queue(db, user, limit=10)
        if not queue:
            stats["skipped"] += 1
            continue
        first_name = (user.full_name or "there").split(" ")[0]
        result = send_template(
            prefs.phone_number or "",
            _template("WHATSAPP_TEMPLATE_FLOW_ALERT", "offerflow_flow_alert"),
            [first_name, str(len(queue)), f"{app_url.rstrip('/')}/flow"],
        )
        if result.sent:
            stats["sent"] += 1
        else:
            stats["skipped"] += 1
    return stats


# --- Inbound webhook ---------------------------------------------------------


def verify_webhook_signature(raw_body: bytes, signature_header: str | None) -> bool:
    """Validates Meta's X-Hub-Signature-256. When WHATSAPP_APP_SECRET is
    not set (early setup), returns True so the webhook can be wired before
    the secret is copied over — the verify-token handshake still gates
    setup, and docs/whatsapp-live.md lists setting the secret as required
    before real traffic."""
    secret = _env("WHATSAPP_APP_SECRET")
    if not secret:
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.removeprefix("sha256="))


@dataclass
class InboundResult:
    handled: int = 0
    verified: int = 0
    opted_out: int = 0
    ignored: int = 0
    actions: list[str] = field(default_factory=list)


def _find_prefs_by_phone(db: Session, wa_id: str) -> NotificationPreference | None:
    """Matches an inbound WhatsApp id (digits, no '+') to a saved phone."""
    candidates = db.scalars(
        select(NotificationPreference).where(NotificationPreference.phone_number.is_not(None))
    )
    for prefs in candidates:
        if (prefs.phone_number or "").lstrip("+") == wa_id:
            return prefs
    return None


def handle_inbound_payload(db: Session, payload: dict) -> InboundResult:
    """Processes a WhatsApp webhook payload: opt-in/opt-out keywords.

    Any first inbound message from a number that has a pending opt-in
    verifies it (the person demonstrably controls the number and reached
    out); an explicit YES/START does the same with intent recorded, and
    STOP disables WhatsApp for that user at once.
    """
    result = InboundResult()
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for message in value.get("messages", []):
                wa_id = message.get("from", "")
                prefs = _find_prefs_by_phone(db, wa_id)
                if prefs is None:
                    result.ignored += 1
                    continue
                text = ""
                if message.get("type") == "text":
                    text = (message.get("text") or {}).get("body", "").strip().lower()
                if text in OPT_OUT_KEYWORDS:
                    prefs.whatsapp_enabled = False
                    prefs.whatsapp_opt_in_status = "not_opted_in"
                    prefs.whatsapp_opted_in_at = None
                    result.opted_out += 1
                    result.actions.append(f"opted_out:{prefs.user_id}")
                elif prefs.whatsapp_opt_in_status == "pending" and (
                    text in OPT_IN_KEYWORDS or text
                ):
                    prefs.whatsapp_opt_in_status = "verified"
                    prefs.whatsapp_opted_in_at = datetime.now(timezone.utc)
                    result.verified += 1
                    result.actions.append(f"verified:{prefs.user_id}")
                result.handled += 1
    db.commit()
    return result
