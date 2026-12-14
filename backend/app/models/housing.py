"""Housing, roommates, friends, and city cohorts (Phase 7).

Privacy by construction:
- A ``HousingListing`` has city + neighborhood only — there is deliberately
  no street-address column, so an exact address can never leak through the
  API. Owners share the address themselves after accepting a connection.
- ``contact_preference`` is free text the owner typed (e.g. "DM me on
  Instagram @..."). The API only returns it to the owner, to users with an
  accepted connection, or — for listings — when the owner explicitly set
  ``contact_public``. Account emails are never exposed here.
- Roommate profiles and cohort membership are opt-in: a profile exists only
  because its owner created one, matches/cohorts list only active profiles,
  and cohort membership additionally requires ``cohort_visible``.
- There are no seeded listings, profiles, or posts; empty is the honest
  state until real users opt in.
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


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class HousingListing(Base):
    """One user-posted sublet / room / apartment. City + neighborhood only."""

    __tablename__ = "housing_listings"
    __table_args__ = (
        CheckConstraint(
            "listing_type IN ('sublet', 'room', 'apartment')",
            name="ck_housing_listings_type",
        ),
        CheckConstraint("price_cents > 0", name="ck_housing_listings_price_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    owner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    city: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    neighborhood: Mapped[str | None] = mapped_column(String(120), nullable=True)
    listing_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    # Monthly price in cents (e.g. 120000 = $1,200/mo), matching the
    # roommate budget unit so filters compare like with like.
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    available_from: Mapped[date] = mapped_column(Date, nullable=False)
    # Null means open-ended (no fixed end date).
    available_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    furnished: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    transit_notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    photo_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    contact_preference: Mapped[str | None] = mapped_column(String(300), nullable=True)
    # Owner opt-in: show contact_preference to everyone, not just accepted
    # connections. Defaults off.
    contact_public: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class RoommateProfile(Base):
    """A user's opt-in roommate/friend profile. One per user; deactivating
    hides it from matches and cohorts without deleting it."""

    __tablename__ = "roommate_profiles"
    __table_args__ = (
        CheckConstraint(
            "cleanliness IS NULL OR (cleanliness >= 1 AND cleanliness <= 5)",
            name="ck_roommate_profiles_cleanliness",
        ),
        CheckConstraint(
            "sleep_schedule IS NULL OR sleep_schedule IN ('early_bird', 'night_owl', 'flexible')",
            name="ck_roommate_profiles_sleep_schedule",
        ),
        CheckConstraint(
            "guests_preference IS NULL OR guests_preference IN "
            "('frequent', 'occasional', 'rare', 'no_guests')",
            name="ck_roommate_profiles_guests_preference",
        ),
        CheckConstraint(
            "gender_preference IN ('any', 'female', 'male', 'nonbinary')",
            name="ck_roommate_profiles_gender_preference",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, unique=True, index=True
    )
    # Shown in matches/cohorts; falls back to the account full_name in the
    # API when unset. Lets users use a first name only if they prefer.
    display_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    city: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    company: Mapped[str | None] = mapped_column(String(200), nullable=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    # Monthly budget ceiling in cents, same unit as listing price_cents.
    budget_max_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sleep_schedule: Mapped[str | None] = mapped_column(String(20), nullable=True)
    cleanliness: Mapped[int | None] = mapped_column(Integer, nullable=True)
    guests_preference: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Who the user is comfortable living with, self-described. Stored and
    # shown, but never scored: profiles carry no gender field to match it
    # against, and the API does not infer one.
    gender_preference: Mapped[str] = mapped_column(String(20), nullable=False, default="any")
    languages: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    school: Mapped[str | None] = mapped_column(String(200), nullable=True)
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    contact_preference: Mapped[str | None] = mapped_column(String(300), nullable=True)
    # Separate opt-in for appearing in the city+season cohort member list.
    cohort_visible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class ConnectionRequest(Base):
    """One user's request to connect (roommate or friend).

    The unique constraint is directional (requester, recipient, kind); the
    service additionally rejects/revives reverse-direction rows so a pair
    has at most one row per kind. ``blocked`` rows double as the block
    record: a block in either direction, under either kind, stops new
    requests and hides listings/matches/cohort content between the pair.
    Accepting a connection is what unlocks ``contact_preference``.
    """

    __tablename__ = "connection_requests"
    __table_args__ = (
        UniqueConstraint(
            "requester_id",
            "recipient_id",
            "kind",
            name="uq_connection_requests_pair_kind",
        ),
        CheckConstraint("kind IN ('roommate', 'friend')", name="ck_connection_requests_kind"),
        CheckConstraint(
            "status IN ('pending', 'accepted', 'declined', 'blocked')",
            name="ck_connection_requests_status",
        ),
        CheckConstraint("requester_id != recipient_id", name="ck_connection_requests_not_self"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    requester_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    recipient_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class CohortPost(Base):
    """A post in a city+season cohort (meetup, question, tip).

    Cohorts themselves are derived — city + season computed from opt-in
    roommate profiles — so there is no cohort table; posts carry the
    city/season they were written for (season slug like ``summer-2027``).
    """

    __tablename__ = "cohort_posts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    author_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    city: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    season: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    event_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
