"""Notification preferences: storage and the WhatsApp opt-in state machine.

Opting in records ``pending``; when the WhatsApp Cloud API is configured
(docs/whatsapp-live.md), saving also sends the opt-in template and the
user's reply (handled by the webhook in whatsapp_service) is what moves
them to ``verified`` — verification is never granted by a client payload.
The email job digest remains wired here too: saving preferences syncs
``users.digest_enabled`` to (email channel AND new-matches category),
and ``job_service.send_digests`` double-checks the preference row.
"""

import contextlib
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.notifications import NotificationPreference
from app.models.user import User
from app.schemas.notifications import (
    NotificationPreferencesRead,
    NotificationPreferencesUpdate,
)


# Sending is live exactly when the WhatsApp Cloud API is configured
# (WHATSAPP_TOKEN + WHATSAPP_PHONE_NUMBER_ID, see docs/whatsapp-live.md).
# Kept as a function so the value follows the environment, not import time.
def _whatsapp_sending_live() -> bool:
    from app.services import whatsapp_service

    return whatsapp_service.is_configured()


def get_preferences(db: Session, user_id: int) -> NotificationPreference | None:
    return db.scalar(
        select(NotificationPreference).where(NotificationPreference.user_id == user_id)
    )


def preferences_read(db: Session, user: User) -> NotificationPreferencesRead:
    """The caller's preferences. Defaults (no row created) for a user who
    has never saved: email follows their existing digest opt-in/out so the
    new UI never silently re-enables a digest they turned off."""
    prefs = get_preferences(db, user.id)
    if prefs is None:
        return NotificationPreferencesRead(
            email_enabled=user.digest_enabled,
            whatsapp_enabled=False,
            in_app_enabled=True,
            category_deadlines=True,
            category_new_matches=True,
            category_visa_news=True,
            category_weekly_summary=True,
            category_referral_requests=True,
            quiet_hours_enabled=False,
            quiet_hours_start=None,
            quiet_hours_end=None,
            timezone="America/Chicago",
            phone_number=None,
            whatsapp_opt_in_status="not_opted_in",
            whatsapp_sending_live=_whatsapp_sending_live(),
            updated_at=None,
        )
    return NotificationPreferencesRead(
        email_enabled=prefs.email_enabled,
        whatsapp_enabled=prefs.whatsapp_enabled,
        in_app_enabled=prefs.in_app_enabled,
        category_deadlines=prefs.category_deadlines,
        category_new_matches=prefs.category_new_matches,
        category_visa_news=prefs.category_visa_news,
        category_weekly_summary=prefs.category_weekly_summary,
        category_referral_requests=prefs.category_referral_requests,
        quiet_hours_enabled=prefs.quiet_hours_enabled,
        quiet_hours_start=prefs.quiet_hours_start,
        quiet_hours_end=prefs.quiet_hours_end,
        timezone=prefs.timezone,
        phone_number=prefs.phone_number,
        whatsapp_opt_in_status=prefs.whatsapp_opt_in_status,
        whatsapp_sending_live=_whatsapp_sending_live(),
        updated_at=prefs.updated_at,
    )


def _derive_whatsapp_status(
    prefs: NotificationPreference, payload: NotificationPreferencesUpdate
) -> str:
    """Opt-in state after a save. ``verified`` can only be kept, never
    granted here: it requires the future provider verification flow, and
    changing the number (or turning WhatsApp off) drops back out of it."""
    if not payload.whatsapp_enabled or not payload.phone_number:
        return "not_opted_in"
    if prefs.whatsapp_opt_in_status == "verified" and prefs.phone_number == payload.phone_number:
        return "verified"
    return "pending"


def save_preferences(
    db: Session, user: User, payload: NotificationPreferencesUpdate
) -> NotificationPreferencesRead:
    prefs = get_preferences(db, user.id)
    if prefs is None:
        prefs = NotificationPreference(user_id=user.id)
        db.add(prefs)

    previous_status = prefs.whatsapp_opt_in_status
    new_status = _derive_whatsapp_status(prefs, payload)
    if new_status == "pending" and previous_status != "pending":
        prefs.whatsapp_opted_in_at = datetime.now(timezone.utc)
    elif new_status == "not_opted_in":
        prefs.whatsapp_opted_in_at = None

    prefs.email_enabled = payload.email_enabled
    prefs.whatsapp_enabled = payload.whatsapp_enabled
    prefs.in_app_enabled = payload.in_app_enabled
    prefs.category_deadlines = payload.category_deadlines
    prefs.category_new_matches = payload.category_new_matches
    prefs.category_visa_news = payload.category_visa_news
    prefs.category_weekly_summary = payload.category_weekly_summary
    prefs.category_referral_requests = payload.category_referral_requests
    prefs.quiet_hours_enabled = payload.quiet_hours_enabled
    prefs.quiet_hours_start = payload.quiet_hours_start
    prefs.quiet_hours_end = payload.quiet_hours_end
    prefs.timezone = payload.timezone
    prefs.phone_number = payload.phone_number
    prefs.whatsapp_opt_in_status = new_status

    # The one live delivery these preferences control today: the email job
    # digest is exactly "email channel + new matches category".
    user.digest_enabled = payload.email_enabled and payload.category_new_matches

    db.commit()
    db.refresh(prefs)

    # Fresh opt-in with a live provider: send the opt-in template so the
    # user can reply YES and become verified. Best-effort by design — a
    # Meta outage must never fail saving preferences; the status stays
    # pending and the send can be retried by re-saving.
    if (
        new_status == "pending"
        and previous_status != "pending"
        and payload.phone_number
        and _whatsapp_sending_live()
    ):
        from app.services import whatsapp_service

        with contextlib.suppress(Exception):
            whatsapp_service.send_opt_in_confirmation(
                payload.phone_number, (user.full_name or "there").split(" ")[0]
            )

    return preferences_read(db, user)


def email_digest_allowed(db: Session, user: User) -> bool:
    """Second gate for send_digests, so a preference row that disables the
    email channel or new-matches category is honored even if digest_enabled
    was toggled through the older endpoint afterwards."""
    prefs = get_preferences(db, user.id)
    if prefs is None:
        return True
    return prefs.email_enabled and prefs.category_new_matches
