"""Intelligence feed: visa/policy news, live-opening alert rules, opportunities.

Phases 4-6. Design notes:

- ``NewsItem`` rows are shared across users (public Federal Register
  documents), never user-owned. ``summary`` is extractive only — the first
  sentences of the source abstract, copied verbatim — so the feed never
  states a legal conclusion the source did not. Readers are always sent to
  ``url`` for the authoritative text.
- ``AlertRule`` rows are user-owned: a saved filter over live openings
  (track / F-1-open-only / keywords) evaluated by
  ``app.services.live_service.matches_alert``.
- ``Opportunity`` rows are a curated, shared catalog (scholarships,
  fellowships, hackathons) seeded idempotently from
  ``app/data/opportunities.json``. Deadlines in the seed are deliberately
  left null with a ``deadline_note`` telling readers to verify the current
  cycle, rather than publishing a date that may already be stale.
  ``eligibility`` is a JSON object: ``{"f1": "open"|"verify"|"restricted",
  "hbcu": bool, "tracks": [...], "tags": [...]}``.
"""

from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

NEWS_CATEGORIES = (
    "cpt",
    "opt",
    "stem-opt",
    "h1b",
    "f1-status",
    "visa-bulletin",
    "policy",
)
TRACKS = ("swe", "ds", "ml", "security", "pm")
OPPORTUNITY_KINDS = ("scholarship", "fellowship", "hackathon")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class NewsItem(Base):
    """One immigration-policy document (e.g. a Federal Register rule/notice)."""

    __tablename__ = "news_items"
    __table_args__ = (
        UniqueConstraint("external_id", name="uq_news_items_external_id"),
        CheckConstraint(
            "category IN ('cpt', 'opt', 'stem-opt', 'h1b', 'f1-status', 'visa-bulletin', 'policy')",
            name="ck_news_items_category",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    # Ingest source slug, e.g. "federal_register".
    source: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    # The source's own document id (Federal Register document_number).
    external_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(String(1000), nullable=False)
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    # Extractive summary: first two sentences of raw_abstract, verbatim.
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Plain-language groups the document mentions, e.g. ["F-1 students on OPT"].
    who_affected: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    raw_abstract: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class AlertRule(Base):
    """A user's saved filter over live openings. ``track`` null = any track;
    empty ``keywords`` = no keyword filter (any of the keywords may match)."""

    __tablename__ = "alert_rules"
    __table_args__ = (
        CheckConstraint(
            "track IS NULL OR track IN ('swe', 'ds', 'ml', 'security', 'pm')",
            name="ck_alert_rules_track",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    track: Mapped[str | None] = mapped_column(String(20), nullable=True)
    f1_open_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    keywords: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class Opportunity(Base):
    """One curated scholarship / fellowship / hackathon catalog entry."""

    __tablename__ = "opportunities"
    __table_args__ = (
        UniqueConstraint("url", name="uq_opportunities_url"),
        CheckConstraint(
            "kind IN ('scholarship', 'fellowship', 'hackathon')",
            name="ck_opportunities_kind",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    org: Mapped[str] = mapped_column(String(200), nullable=False)
    url: Mapped[str] = mapped_column(String(1000), nullable=False)
    # Null when the cycle date must be verified on the program site;
    # deadline_note then says so explicitly instead of guessing a date.
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    deadline_note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    eligibility: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    amount: Mapped[str | None] = mapped_column(String(120), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
