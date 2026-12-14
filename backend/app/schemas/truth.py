"""Truth Engine API schemas (Phase 9).

No schema here carries a user id, email, name, contributor hash, or source
application id — aggregate responses are k-anonymous by construction in
``app.services.truth_service``.
"""

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

TruthTrack = Literal["swe", "ds", "ml", "security", "pm", "other"]
Confidence = Literal["early signal", "solid", "strong"]

_SCHOOL_TYPE_RE = re.compile(r"^[a-z0-9]+(?:[_-][a-z0-9]+)*$")


class TruthConsentUpdate(BaseModel):
    """PUT /truth/consent payload.

    ``school_type`` (coarse slug, e.g. "hbcu", "hsi", "community_college")
    and ``f1`` are self-declared here because the user profile does not
    carry them. Each value is stored — and copied onto derived events —
    only while its ``share_*`` flag is true; sending a value with the flag
    off scrubs it.
    """

    opted_in: bool
    share_school_type: bool = False
    share_f1: bool = False
    school_type: str | None = Field(default=None, max_length=40)
    f1: bool | None = None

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


class TruthConsentRead(BaseModel):
    opted_in: bool
    share_school_type: bool
    share_f1: bool
    school_type: str | None
    f1: bool | None
    outcomes_contributed: int
    updated_at: datetime | None


class TruthRefreshResponse(BaseModel):
    opted_in: bool
    outcomes_contributed: int
    created: int
    updated: int
    removed: int


class MyContributionRead(BaseModel):
    opted_in: bool
    outcomes_contributed: int
    unlocked: bool


class FunnelRead(BaseModel):
    """Applications reaching at least each stage, plus total rejections."""

    applied: int
    online_assessment: int
    recruiter_screen: int
    technical_interview: int
    final_round: int
    offer: int
    rejected: int


class CompanyStatsRead(BaseModel):
    """Company statistics. When ``suppressed`` is true (fewer than 5
    distinct contributors) every count and rate is null and only
    ``contributors_range="<5"`` is shown. Rates are fractions 0-1:
    oa_rate = reached Online Assessment or beyond, interview_rate =
    reached Recruiter Screen or beyond, offer_rate = reached Offer.
    ``f1_interview_rate`` is null with ``f1_suppressed=true`` unless the
    F-1 subgroup alone has 5+ distinct contributors. ``sample`` is true
    when seeded sample rows were included in the numbers.
    """

    company: str
    company_normalized: str
    season: str | None
    track: str | None
    suppressed: bool
    contributors_range: str | None
    contributors: int | None
    applications: int | None
    response_rate: float | None
    oa_rate: float | None
    interview_rate: float | None
    offer_rate: float | None
    median_days_to_response: float | None
    f1_interview_rate: float | None
    f1_suppressed: bool
    funnel: FunnelRead | None
    confidence: Confidence | None
    sample: bool


class CompanySearchItem(BaseModel):
    company: str
    company_normalized: str
    suppressed: bool
    contributors_range: str | None
    contributors: int | None
    applications: int | None
    sample: bool


class CompanySearchResponse(BaseModel):
    results: list[CompanySearchItem]
    count: int
