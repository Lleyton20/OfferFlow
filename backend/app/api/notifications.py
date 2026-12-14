"""Notification preferences endpoints.

GET/PUT /notifications/preferences, authenticated, owner-only: the phone
number in the response is the caller's own and is never exposed anywhere
else. Saving WhatsApp preferences records opt-in intent; when the Cloud
API is configured (docs/whatsapp-live.md) it also triggers the opt-in
template, and ``whatsapp_opt_in_status`` reaches ``verified`` only via
the user's WhatsApp reply on the webhook.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.notifications import (
    NotificationPreferencesRead,
    NotificationPreferencesUpdate,
)
from app.services import notification_service

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("/preferences", response_model=NotificationPreferencesRead)
def get_preferences(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """The caller's preferences, or defaults if they have never saved."""
    return notification_service.preferences_read(db, current_user)


@router.put("/preferences", response_model=NotificationPreferencesRead)
def put_preferences(
    payload: NotificationPreferencesUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Replace the caller's preferences. WhatsApp opt-in lands as
    ``pending`` until the user confirms on WhatsApp; the email +
    new-matches toggles also drive the existing daily job digest."""
    return notification_service.save_preferences(db, current_user, payload)
