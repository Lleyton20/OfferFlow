"""Referral chain + CPT employer database API schemas (v1).

No schema here carries an email, user id, or contributor hash. People are
identified to each other by display name only; CPT data is aggregate-only
and k-anonymous (suppressed below 5 distinct contributors).
"""

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

RequestStatus = Literal["pending", "accepted", "declined", "completed"]
# What the pledger can set via PATCH; "pending" is not a valid response.
ResponseStatus = Literal["accepted", "declined", "completed"]
Confidence = Literal["early signal", "solid", "strong"]

_SEASON_RE = re.compile(r"^(spring|summer|fall|winter)-20\d{2}$")
_SCHOOL_TYPE_RE = re.compile(r"^[a-z0-9]+(?:[_-][a-z0-9]+)*$")


def _clean_required(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("must not be blank")
    return cleaned


class PledgeCreate(BaseModel):
    company: str = Field(max_length=200)
    role_area: str = Field(max_length=100)
    slots_total: int = Field(ge=1, le=50)
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("company", "role_area")
    @classmethod
    def _required(cls, value: str) -> str:
        return _clean_required(value)

    @field_validator("notes")
    @classmethod
    def _clean_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class PledgeRead(BaseModel):
    id: int
    company: str
    company_normalized: str
    role_area: str
    slots_total: int
    slots_used: int
    slots_remaining: int
    notes: str | None
    is_active: bool
    # Display name only — never an email or user id.
    pledger_name: str
    is_mine: bool
    created_at: datetime


class PledgeListResponse(BaseModel):
    results: list[PledgeRead]
    count: int


class ReferralRequestCreate(BaseModel):
    message: str = Field(max_length=2000)
    resume_url: str | None = Field(default=None, max_length=500)

    @field_validator("message")
    @classmethod
    def _required(cls, value: str) -> str:
        return _clean_required(value)

    @field_validator("resume_url")
    @classmethod
    def _clean_resume_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if not cleaned.lower().startswith(("http://", "https://")):
            raise ValueError("resume_url must start with http:// or https://")
        return cleaned


class ReferralRequestRead(BaseModel):
    id: int
    pledge_id: int
    company: str
    role_area: str
    message: str
    resume_url: str | None
    status: RequestStatus
    # The other party's display name: the pledger for sent requests, the
    # requester for received ones. Never an email or user id.
    counterpart_name: str
    created_at: datetime
    updated_at: datetime


class ReferralRequestsResponse(BaseModel):
    sent: list[ReferralRequestRead]
    received: list[ReferralRequestRead]


class ReferralRespond(BaseModel):
    """PATCH body: the pledger's response to a request."""

    status: ResponseStatus


class CptReportCreate(BaseModel):
    company: str = Field(max_length=200)
    cpt_accepted: bool
    # Null = don't know / not answering for OPT.
    opt_accepted: bool | None = None
    season: str = Field(max_length=20)
    school_type: str | None = Field(default=None, max_length=40)

    @field_validator("company")
    @classmethod
    def _required(cls, value: str) -> str:
        return _clean_required(value)

    @field_validator("season")
    @classmethod
    def _clean_season(cls, value: str) -> str:
        cleaned = re.sub(r"[\s_]+", "-", value.strip().lower())
        if not _SEASON_RE.match(cleaned):
            raise ValueError("season must look like 'summer-2027'")
        return cleaned

    @field_validator("school_type")
    @classmethod
    def _normalize_school_type(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = re.sub(r"\s+", "_", value.strip().lower())
        if not cleaned:
            return None
        if not _SCHOOL_TYPE_RE.match(cleaned):
            raise ValueError("school_type must be a coarse slug like 'hbcu'")
        return cleaned


class CptReportRead(BaseModel):
    """Echo of the caller's own report. No contributor hash, no user id."""

    company: str
    company_normalized: str
    cpt_accepted: bool
    opt_accepted: bool | None
    season: str
    school_type: str | None
    created_at: datetime
    updated_at: datetime


class CptCompanyRead(BaseModel):
    """Pooled CPT/OPT stats for one company (all seasons).

    When ``suppressed`` is true (fewer than 5 distinct contributors) every
    count and rate is null and only ``contributors_range="<5"`` is shown.
    Rates are fractions 0-1. ``opt_acceptance_rate`` is null with
    ``opt_suppressed=true`` unless the subgroup that answered for OPT
    alone has 5+ distinct contributors.
    """

    company: str
    company_normalized: str
    suppressed: bool
    contributors_range: str | None
    contributors: int | None
    reports: int | None
    cpt_acceptance_rate: float | None
    opt_acceptance_rate: float | None
    opt_suppressed: bool
    confidence: Confidence | None


class CptSearchResponse(BaseModel):
    results: list[CptCompanyRead]
    count: int
