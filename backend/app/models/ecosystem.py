"""Ecosystem hub: roadmap progress and opt-in mentorship.

Roadmap content itself (titles, steps, resources) lives in the frontend
(``frontend/src/data/ecosystem.ts``); the backend only stores which steps a
user has completed, keyed by the frontend's ``roadmap_id``/``step_id``
slugs. That keeps content edits deployable without a migration, at the cost
of the backend not knowing a roadmap's total step count.

Mentorship is strictly opt-in: a ``MentorProfile`` exists only because its
owner created one, it is listed only while ``is_active``, and the only
contact detail ever exposed is the free-text ``contact_preference`` the
mentor typed themselves — never the account email. There are no seeded or
sample mentors; an empty directory is the honest state until real users
opt in.
"""

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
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


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RoadmapProgress(Base):
    """One completed roadmap step for one user.

    A row exists iff the step is completed; un-completing deletes the row.
    The unique constraint makes marking a step complete idempotent.
    """

    __tablename__ = "roadmap_progress"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "roadmap_id", "step_id", name="uq_roadmap_progress_user_roadmap_step"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    roadmap_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    step_id: Mapped[str] = mapped_column(String(128), nullable=False)
    completed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class MentorProfile(Base):
    """A user's opt-in mentor listing. One per user; deactivating hides it
    from the directory without deleting it (or its past requests)."""

    __tablename__ = "mentor_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, unique=True, index=True
    )
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    school_or_company: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # Whitelisted track slugs (see app.schemas.ecosystem.TRACKS).
    tracks: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    # Free-text communities the mentor identifies with / can speak to,
    # e.g. ["HBCU", "First-gen"]. Self-described only.
    identities: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    f1_experience: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # How the mentor wants to be reached, in their own words. This is the
    # only contact detail the API ever returns for a mentor.
    contact_preference: Mapped[str | None] = mapped_column(String(300), nullable=True)
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    requests: Mapped[list["MentorRequest"]] = relationship(
        "MentorRequest",
        back_populates="mentor_profile",
        cascade="all, delete-orphan",
        order_by="MentorRequest.created_at.desc()",
    )


class MentorRequest(Base):
    """One user's request to connect with a mentor. The mentor accepts or
    declines; accepting shares nothing automatically — the mentor replies
    through whatever channel their ``contact_preference`` describes."""

    __tablename__ = "mentor_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'accepted', 'declined')",
            name="ck_mentor_requests_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    requester_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    mentor_profile_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("mentor_profiles.id"), nullable=False, index=True
    )
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    mentor_profile: Mapped["MentorProfile"] = relationship(
        "MentorProfile", back_populates="requests"
    )
