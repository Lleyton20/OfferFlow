from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SponsorshipRead(BaseModel):
    """Sponsorship classification for one posting (see services/sponsorship.py)."""

    status: Literal["excluded", "friendly", "h1b_history", "unstated"]
    label: str
    evidence: str | None
    f1_cpt_open: bool


class SponsorshipCounts(BaseModel):
    excluded: int = 0
    friendly: int = 0
    h1b_history: int = 0
    unstated: int = 0


class JobPostingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: str
    company: str
    title: str
    location: str | None
    url: str
    job_type: str
    category: str | None
    tags: list[str]
    posted_at: datetime | None
    first_seen_at: datetime
    sponsorship: SponsorshipRead


class RecommendationRead(BaseModel):
    job: JobPostingRead
    score: float
    reasons: list[str]
    state: str | None


class DiscoveryStats(BaseModel):
    active: int
    new_this_week: int
    by_type: dict[str, int]
    last_refreshed_at: datetime | None
    # Sponsorship status counts over all active postings.
    sponsorship: SponsorshipCounts = Field(default_factory=SponsorshipCounts)


class JobPreferences(BaseModel):
    job_keywords: list[str] | None = Field(default=None, max_length=20)
    digest_enabled: bool | None = None
