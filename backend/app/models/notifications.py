"""Notification preferences, including the future WhatsApp companion.

One row per user. This step stores preferences only: no WhatsApp provider
is configured and nothing is sent. ``whatsapp_opt_in_status`` is therefore
server-derived and can only reach ``pending`` here — ``verified`` is
reserved for a future provider-backed phone verification (see
docs/whatsapp-companion.md) and is never set from a client payload.

``phone_number`` is private: it is returned only to its owner through the
authenticated preferences endpoint and must never appear in any public,
shared, or aggregate response.
"""

from datetime import datetime, timezone

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

WHATSAPP_OPT_IN_STATUSES = ("not_opted_in", "pending", "verified")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"
    __table_args__ = (
        CheckConstraint(
            "whatsapp_opt_in_status IN ('not_opted_in', 'pending', 'verified')",
            name="ck_notification_preferences_whatsapp_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )

    # Channels.
    email_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    whatsapp_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    in_app_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Categories.
    category_deadlines: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    category_new_matches: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    category_visa_news: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    category_weekly_summary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    category_referral_requests: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Quiet hours are local wall-clock times ("HH:MM") in ``timezone``.
    # A window may wrap past midnight (e.g. 22:00 -> 07:00).
    quiet_hours_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    quiet_hours_start: Mapped[str | None] = mapped_column(String(5), nullable=True)
    quiet_hours_end: Mapped[str | None] = mapped_column(String(5), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="America/Chicago")

    # E.164 (e.g. +13125550142), normalized by the API schema. Owner-only.
    phone_number: Mapped[str | None] = mapped_column(String(16), nullable=True)
    whatsapp_opt_in_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="not_opted_in"
    )
    whatsapp_opted_in_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
