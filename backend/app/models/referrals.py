"""Referral chain + CPT employer database (v1).

Two features, deliberately different privacy postures:

- Referral board: a ``ReferralPledge`` is a public offer by an employee or
  alum to refer people into a company; ``ReferralRequest`` rows are the
  asks against it. Pledges/requests are tied to real users (someone has to
  make the referral), but the API only ever exposes display names — never
  emails or user ids (see ``app.api.referrals``). A slot is consumed when a
  request is *accepted* (or later completed), never by a pending ask, so
  ``slots_used`` is computed from request statuses rather than stored.
- CPT employer database: ``CptReport`` rows are opt-in, self-reported
  "did this employer accept CPT/OPT" data points. They carry no user id,
  email, or name — only a salted hash of the contributor (same approach as
  the Truth Engine, see ``app.services.referral_service.contributor_hash``)
  used to enforce one report per person per company per season and to
  count distinct contributors for k-anonymity. Aggregates are suppressed
  below 5 distinct contributors.
"""

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

REQUEST_STATUSES = ("pending", "accepted", "declined", "completed")
# Statuses that consume one of a pledge's slots.
SLOT_HOLDING_STATUSES = ("accepted", "completed")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ReferralPledge(Base):
    """One employee/alum pledging referral slots at a company."""

    __tablename__ = "referral_pledges"
    __table_args__ = (CheckConstraint("slots_total >= 1", name="ck_referral_pledges_slots_total"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Display name as the pledger typed it, plus the normalized key
    # (app.services.sponsorship.normalize_company) for company filtering.
    company: Mapped[str] = mapped_column(String(200), nullable=False)
    company_normalized: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    role_area: Mapped[str] = mapped_column(String(100), nullable=False)
    slots_total: Mapped[int] = mapped_column(Integer, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # DELETE is a soft delete (is_active=False) so request history survives.
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    requests: Mapped[list["ReferralRequest"]] = relationship(
        back_populates="pledge", cascade="all, delete-orphan"
    )

    @property
    def slots_used(self) -> int:
        """Computed, never stored: accepted/completed requests hold slots."""
        return sum(1 for request in self.requests if request.status in SLOT_HOLDING_STATUSES)

    @property
    def slots_remaining(self) -> int:
        return max(0, self.slots_total - self.slots_used)


class ReferralRequest(Base):
    """One person's ask against a pledge."""

    __tablename__ = "referral_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'accepted', 'declined', 'completed')",
            name="ck_referral_requests_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    requester_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    pledge_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("referral_pledges.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    message: Mapped[str] = mapped_column(Text, nullable=False)
    resume_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    pledge: Mapped[ReferralPledge] = relationship(back_populates="requests")


class CptReport(Base):
    """One opt-in, anonymized "this employer accepted my CPT/OPT" report.

    No user id: ``contributor_hash`` is a salted HMAC of the user id,
    internal only, never serialized. The unique constraint makes
    re-reporting the same company+season an update, not a second vote.
    """

    __tablename__ = "cpt_reports"
    __table_args__ = (
        UniqueConstraint(
            "contributor_hash",
            "company_normalized",
            "season",
            name="uq_cpt_reports_contributor_company_season",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    contributor_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    company_normalized: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    company_display: Mapped[str] = mapped_column(String(200), nullable=False)
    cpt_accepted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # Null = the reporter doesn't know / didn't answer for OPT.
    opt_accepted: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # Recruiting season slug, e.g. "summer-2027".
    season: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    # Coarse, self-declared, optional (e.g. "hbcu"); stored for future
    # breakdowns, not aggregated in v1.
    school_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
