"""Truth Engine: opt-in, anonymized application-outcome sharing (Phase 9).

Privacy design, in one place:

- ``TruthConsent`` is the only row tied to a user. Sharing is off by
  default; nothing is derived until ``opted_in`` is true, and opting out
  deletes the user's derived ``OutcomeEvent`` rows (see
  ``app.services.truth_service``).
- ``OutcomeEvent`` rows are anonymized at derivation time. They carry no
  user id, email, name, school name, role title, notes, or exact dates —
  only a salted hash of the user id (``contributor_hash``, used to count
  distinct contributors for k-anonymity and to delete a user's events on
  opt-out), a coarse week bucket, and aggregate-friendly outcome fields.
  ``source_application_id`` is internal bookkeeping for idempotent refresh
  and cascade deletion; it is never serialized by the API.
- ``school_type`` / ``f1`` are copied onto an event only when the user both
  self-declared the value at consent time and left the matching
  ``share_*`` flag on. The user profile has no such fields, so the consent
  row is where the self-declared values live — and a value is scrubbed
  from the consent row whenever its share flag is off.
- Sample/demo rows have ``source="sample"`` and fictional companies; they
  are excluded from statistics unless a caller explicitly asks to include
  them (demo page), and responses flag when sample data is included.
"""

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

# Stage ranks for OutcomeEvent.stage_reached. "Rejected" is deliberately
# not a rank: a rejection can arrive after any stage, so it is tracked by
# the separate ``rejected`` / ``responded`` flags and stage_reached keeps
# the furthest progress stage actually reached.
STAGE_RANKS: dict[str, int] = {
    "Applied": 0,
    "Online Assessment": 1,
    "Recruiter Screen": 2,
    "Technical Interview": 3,
    "Final Round": 4,
    "Offer": 5,
}
STAGE_LABELS: dict[int, str] = {
    0: "applied",
    1: "online_assessment",
    2: "recruiter_screen",
    3: "technical_interview",
    4: "final_round",
    5: "offer",
}

TRACKS = ("swe", "ds", "ml", "security", "pm", "other")
# Mirrors app.services.sponsorship.Status.
SPONSORSHIP_STATUSES = ("excluded", "friendly", "h1b_history", "unstated")
EVENT_SOURCES = ("derived", "sample")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TruthConsent(Base):
    """One user's Truth Engine sharing choices. One row per user."""

    __tablename__ = "truth_consents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    opted_in: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    share_school_type: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    share_f1: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Self-declared at consent time (e.g. "hbcu"); stored only while
    # share_school_type is on, scrubbed to null when it is turned off.
    school_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # Self-declared F-1 status; same scrubbing rule via share_f1.
    f1: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class OutcomeEvent(Base):
    """One anonymized application outcome, derived from an Application row
    (``source="derived"``) or seeded for the demo page (``source="sample"``).
    """

    __tablename__ = "outcome_events"
    __table_args__ = (
        # One derived event per application makes refresh idempotent.
        # Sample rows leave this null (multiple nulls are allowed).
        UniqueConstraint("source_application_id", name="uq_outcome_events_source_application"),
        CheckConstraint(
            "stage_reached >= 0 AND stage_reached <= 5",
            name="ck_outcome_events_stage_reached",
        ),
        CheckConstraint(
            "track IN ('swe', 'ds', 'ml', 'security', 'pm', 'other')",
            name="ck_outcome_events_track",
        ),
        CheckConstraint(
            "sponsorship_status IN ('excluded', 'friendly', 'h1b_history', 'unstated')",
            name="ck_outcome_events_sponsorship_status",
        ),
        CheckConstraint("source IN ('derived', 'sample')", name="ck_outcome_events_source"),
        CheckConstraint(
            "days_to_response IS NULL OR days_to_response >= 0",
            name="ck_outcome_events_days_to_response",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    # Normalized company key (app.services.sponsorship.normalize_company):
    # lowercased, punctuation and corporate suffixes stripped.
    company_normalized: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    company_display: Mapped[str] = mapped_column(String(200), nullable=False)
    track: Mapped[str] = mapped_column(String(20), nullable=False, default="other", index=True)
    # Recruiting season slug, e.g. "summer-2027".
    season: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    # Furthest progress stage reached, 0-5 (see STAGE_RANKS).
    stage_reached: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # The company replied at all (any stage past Applied, or a rejection).
    responded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    rejected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Days from date_applied to the first recorded response; null when the
    # company never responded (or the dates could not be parsed).
    days_to_response: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sponsorship_status: Mapped[str] = mapped_column(String(20), nullable=False, default="unstated")
    # Coarse, self-declared, opt-in only; null unless shared (see module doc).
    school_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    f1: Mapped[bool | None] = mapped_column(Boolean, nullable=True, index=True)
    # ISO week the application was submitted, "YYYY-Www" — never an exact date.
    week_bucket: Mapped[str] = mapped_column(String(10), nullable=False)
    # Salted HMAC of the user id (see truth_service.contributor_hash).
    # Internal only: counts distinct contributors, enables opt-out deletion.
    contributor_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="derived", index=True)
    # Internal only, never exposed. Cascade: deleting the application
    # deletes its derived event.
    source_application_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("applications.id", ondelete="CASCADE"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
