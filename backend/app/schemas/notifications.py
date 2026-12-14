"""Notification preference schemas.

The update payload is a full replace (like PUT /truth/consent) and forbids
extra fields, so a client cannot set ``whatsapp_opt_in_status`` — in
particular it cannot claim ``verified``. That status is derived on the
server and stays ``pending`` until a real WhatsApp provider verifies the
number (docs/whatsapp-companion.md).
"""

import re
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

WhatsAppOptInStatus = Literal["not_opted_in", "pending", "verified"]

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_PHONE_STRIP_RE = re.compile(r"[\s().-]+")


def normalize_phone_number(value: str | None) -> str | None:
    """Normalize to E.164 or raise ValueError.

    Accepts an explicit international number ("+263 77 123 4567") and, as a
    convenience for US students, a bare 10-digit US number or 11 digits
    starting with 1. Anything else is rejected rather than guessed at: a
    wrong country code would message a stranger once sending goes live.
    """
    if value is None:
        return None
    cleaned = _PHONE_STRIP_RE.sub("", value.strip())
    if not cleaned:
        return None
    if cleaned.startswith("+"):
        digits = cleaned[1:]
        if not digits.isdigit() or not 7 <= len(digits) <= 15 or digits.startswith("0"):
            raise ValueError("Enter a valid phone number with country code, e.g. +1 312 555 0142")
        return f"+{digits}"
    if not cleaned.isdigit():
        raise ValueError("Enter a valid phone number with country code, e.g. +1 312 555 0142")
    if len(cleaned) == 10:
        return f"+1{cleaned}"
    if len(cleaned) == 11 and cleaned.startswith("1"):
        return f"+{cleaned}"
    raise ValueError("Enter a valid phone number with country code, e.g. +1 312 555 0142")


class NotificationPreferencesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email_enabled: bool
    whatsapp_enabled: bool
    in_app_enabled: bool
    category_deadlines: bool
    category_new_matches: bool
    category_visa_news: bool
    category_weekly_summary: bool
    category_referral_requests: bool
    quiet_hours_enabled: bool = False
    quiet_hours_start: str | None = None
    quiet_hours_end: str | None = None
    timezone: str = Field(default="America/Chicago", min_length=1, max_length=64)
    phone_number: str | None = Field(default=None, max_length=32)

    @field_validator("phone_number")
    @classmethod
    def _normalize_phone(cls, value: str | None) -> str | None:
        return normalize_phone_number(value)

    @field_validator("quiet_hours_start", "quiet_hours_end")
    @classmethod
    def _validate_time(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            return None
        if not _TIME_RE.match(value):
            raise ValueError("Quiet hours must be a time like 22:00")
        return value

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        value = value.strip()
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Choose a valid timezone, e.g. America/Chicago") from exc
        return value

    @model_validator(mode="after")
    def _cross_field_rules(self) -> "NotificationPreferencesUpdate":
        if self.whatsapp_enabled and not self.phone_number:
            raise ValueError("Add a phone number before turning on WhatsApp notifications")
        if self.quiet_hours_enabled:
            if not self.quiet_hours_start or not self.quiet_hours_end:
                raise ValueError("Set both a quiet-hours start and end time")
            if self.quiet_hours_start == self.quiet_hours_end:
                raise ValueError("Quiet-hours start and end can't be the same time")
        return self


class NotificationPreferencesRead(BaseModel):
    email_enabled: bool
    whatsapp_enabled: bool
    in_app_enabled: bool
    category_deadlines: bool
    category_new_matches: bool
    category_visa_news: bool
    category_weekly_summary: bool
    category_referral_requests: bool
    quiet_hours_enabled: bool
    quiet_hours_start: str | None
    quiet_hours_end: str | None
    timezone: str
    # Owner-only: this schema is only ever returned to the authenticated
    # user the preferences belong to.
    phone_number: str | None
    whatsapp_opt_in_status: WhatsAppOptInStatus
    # Honest capability flag: no WhatsApp provider is configured yet, so
    # the UI must say sending is not live instead of implying delivery.
    whatsapp_sending_live: bool = False
    updated_at: datetime | None
