from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.job import SponsorshipRead

NewsCategory = Literal["cpt", "opt", "stem-opt", "h1b", "f1-status", "visa-bulletin", "policy"]
Track = Literal["swe", "ds", "ml", "security", "pm"]
OpportunityKind = Literal["scholarship", "fellowship", "hackathon"]

NEWS_DISCLAIMER = (
    "Summaries are copied from the source document's abstract and are not "
    "legal advice. Always read the linked source and check with your "
    "school's international office before acting."
)
OPPORTUNITY_DISCLAIMER = (
    "Deadlines and eligibility change every cycle — verify both on the "
    "program's own site before applying."
)


def _clean_keywords(value: list[str] | None) -> list[str] | None:
    if value is None:
        return None
    cleaned = [keyword.strip() for keyword in value if keyword.strip()]
    return cleaned[:20]


class NewsItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: str
    external_id: str
    title: str
    url: str
    published_at: datetime
    category: NewsCategory
    summary: str
    who_affected: list[str]
    effective_date: date | None
    raw_abstract: str | None


class NewsListResponse(BaseModel):
    items: list[NewsItemRead]
    count: int
    disclaimer: str = NEWS_DISCLAIMER


class NewsRefreshResponse(BaseModel):
    fetched: int
    added: int
    updated: int
    skipped: int
    errors: dict[str, str]


class LiveOpeningRead(BaseModel):
    id: int
    company: str
    title: str
    location: str | None
    url: str
    source: str
    job_type: str
    category: str | None
    track: Track | None
    tags: list[str]
    posted_at: datetime | None
    first_seen_at: datetime
    sponsorship: SponsorshipRead
    # True unless the posting itself excludes F-1/CPT/sponsorship.
    f1_open: bool


class LiveListResponse(BaseModel):
    items: list[LiveOpeningRead]
    count: int
    window_days: int


class LiveStats(BaseModel):
    openings_today: int
    sources_monitored: int
    last_checked_at: datetime | None


class AlertRuleCreate(BaseModel):
    track: Track | None = None
    f1_open_only: bool = False
    keywords: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("keywords")
    @classmethod
    def _strip_keywords(cls, value: list[str]) -> list[str]:
        return _clean_keywords(value) or []


class AlertRuleUpdate(BaseModel):
    track: Track | None = None
    f1_open_only: bool | None = None
    keywords: list[str] | None = Field(default=None, max_length=20)
    is_active: bool | None = None

    @field_validator("keywords")
    @classmethod
    def _strip_keywords(cls, value: list[str] | None) -> list[str] | None:
        return _clean_keywords(value)


class AlertRuleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    track: Track | None
    f1_open_only: bool
    keywords: list[str]
    is_active: bool
    created_at: datetime
    updated_at: datetime


class AlertRuleListResponse(BaseModel):
    items: list[AlertRuleRead]
    count: int


class OpportunityRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: OpportunityKind
    name: str
    org: str
    url: str
    deadline: date | None
    deadline_note: str | None
    eligibility: dict
    amount: str | None
    description: str | None


class OpportunityListResponse(BaseModel):
    items: list[OpportunityRead]
    count: int
    disclaimer: str = OPPORTUNITY_DISCLAIMER


class OpportunitySeedResponse(BaseModel):
    added: int
    updated: int
    total: int
