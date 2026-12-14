from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ListingType = Literal["sublet", "room", "apartment"]
SleepSchedule = Literal["early_bird", "night_owl", "flexible"]
GuestsPreference = Literal["frequent", "occasional", "rare", "no_guests"]
GenderPreference = Literal["any", "female", "male", "nonbinary"]
ConnectionKind = Literal["roommate", "friend"]
ConnectionStatus = Literal["pending", "accepted", "declined", "blocked"]


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _clean_required(value: str, field: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field} must not be blank")
    return cleaned


class ListingCreate(BaseModel):
    """Create a listing. No address field exists by design — city and
    neighborhood only; share the exact address after accepting a
    connection."""

    city: str = Field(min_length=1, max_length=120)
    neighborhood: str | None = Field(default=None, max_length=120)
    listing_type: ListingType
    price_cents: int = Field(gt=0)
    available_from: date
    available_to: date | None = None
    furnished: bool = False
    transit_notes: str | None = Field(default=None, max_length=500)
    photo_url: str | None = Field(default=None, max_length=1000)
    contact_preference: str | None = Field(default=None, max_length=300)
    contact_public: bool = False
    description: str | None = Field(default=None, max_length=5000)
    is_active: bool = True

    @field_validator("city")
    @classmethod
    def _strip_city(cls, value: str) -> str:
        return _clean_required(value, "city")

    @field_validator("neighborhood", "transit_notes", "contact_preference", "description")
    @classmethod
    def _strip_optional(cls, value: str | None) -> str | None:
        return _clean_optional(value)

    @field_validator("photo_url")
    @classmethod
    def _check_photo_url(cls, value: str | None) -> str | None:
        cleaned = _clean_optional(value)
        if cleaned is not None and not cleaned.startswith(("https://", "http://")):
            raise ValueError("photo_url must start with http:// or https://")
        return cleaned

    @model_validator(mode="after")
    def _check_dates(self) -> "ListingCreate":
        if self.available_to is not None and self.available_to < self.available_from:
            raise ValueError("available_to must be on or after available_from")
        return self


class ListingUpdate(BaseModel):
    """Partial update of the caller's own listing (all fields optional)."""

    city: str | None = Field(default=None, min_length=1, max_length=120)
    neighborhood: str | None = Field(default=None, max_length=120)
    listing_type: ListingType | None = None
    price_cents: int | None = Field(default=None, gt=0)
    available_from: date | None = None
    available_to: date | None = None
    furnished: bool | None = None
    transit_notes: str | None = Field(default=None, max_length=500)
    photo_url: str | None = Field(default=None, max_length=1000)
    contact_preference: str | None = Field(default=None, max_length=300)
    contact_public: bool | None = None
    description: str | None = Field(default=None, max_length=5000)
    is_active: bool | None = None

    @field_validator("city")
    @classmethod
    def _strip_city(cls, value: str | None) -> str | None:
        return None if value is None else _clean_required(value, "city")

    @field_validator("neighborhood", "transit_notes", "contact_preference", "description")
    @classmethod
    def _strip_optional(cls, value: str | None) -> str | None:
        return _clean_optional(value)

    @field_validator("photo_url")
    @classmethod
    def _check_photo_url(cls, value: str | None) -> str | None:
        cleaned = _clean_optional(value)
        if cleaned is not None and not cleaned.startswith(("https://", "http://")):
            raise ValueError("photo_url must start with http:// or https://")
        return cleaned


class ListingRead(BaseModel):
    """A listing as seen by the caller. ``contact_preference`` is null and
    ``contact_hint`` is ``"request connection"`` unless the caller owns the
    listing, the owner set ``contact_public``, or the pair has an accepted
    connection. Never carries an address or the owner's email."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_id: int
    owner_name: str
    is_mine: bool
    city: str
    neighborhood: str | None
    listing_type: ListingType
    price_cents: int
    available_from: date
    available_to: date | None
    furnished: bool
    transit_notes: str | None
    photo_url: str | None
    contact_preference: str | None
    contact_visible: bool
    contact_hint: str | None
    contact_public: bool
    description: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ListingListResponse(BaseModel):
    listings: list[ListingRead]
    count: int


class RoommateProfileUpsert(BaseModel):
    """Create-or-replace payload for the caller's own roommate profile."""

    display_name: str | None = Field(default=None, max_length=120)
    city: str = Field(min_length=1, max_length=120)
    company: str | None = Field(default=None, max_length=200)
    start_date: date
    end_date: date
    budget_max_cents: int | None = Field(default=None, gt=0)
    sleep_schedule: SleepSchedule | None = None
    cleanliness: int | None = Field(default=None, ge=1, le=5)
    guests_preference: GuestsPreference | None = None
    gender_preference: GenderPreference = "any"
    languages: list[str] = Field(default_factory=list, max_length=10)
    school: str | None = Field(default=None, max_length=200)
    bio: str | None = Field(default=None, max_length=2000)
    contact_preference: str | None = Field(default=None, max_length=300)
    cohort_visible: bool = False
    is_active: bool = True

    @field_validator("city")
    @classmethod
    def _strip_city(cls, value: str) -> str:
        return _clean_required(value, "city")

    @field_validator("display_name", "company", "school", "bio", "contact_preference")
    @classmethod
    def _strip_optional(cls, value: str | None) -> str | None:
        return _clean_optional(value)

    @field_validator("languages")
    @classmethod
    def _clean_languages(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            text = item.strip()
            if not text:
                continue
            if len(text) > 40:
                raise ValueError("each language must be at most 40 characters")
            if text.lower() not in {c.lower() for c in cleaned}:
                cleaned.append(text)
        return cleaned

    @model_validator(mode="after")
    def _check_dates(self) -> "RoommateProfileUpsert":
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self


class RoommateProfileUpdate(BaseModel):
    """Partial update of the caller's own roommate profile."""

    display_name: str | None = Field(default=None, max_length=120)
    city: str | None = Field(default=None, min_length=1, max_length=120)
    company: str | None = Field(default=None, max_length=200)
    start_date: date | None = None
    end_date: date | None = None
    budget_max_cents: int | None = Field(default=None, gt=0)
    sleep_schedule: SleepSchedule | None = None
    cleanliness: int | None = Field(default=None, ge=1, le=5)
    guests_preference: GuestsPreference | None = None
    gender_preference: GenderPreference | None = None
    languages: list[str] | None = Field(default=None, max_length=10)
    school: str | None = Field(default=None, max_length=200)
    bio: str | None = Field(default=None, max_length=2000)
    contact_preference: str | None = Field(default=None, max_length=300)
    cohort_visible: bool | None = None
    is_active: bool | None = None

    @field_validator("city")
    @classmethod
    def _strip_city(cls, value: str | None) -> str | None:
        return None if value is None else _clean_required(value, "city")

    @field_validator("display_name", "company", "school", "bio", "contact_preference")
    @classmethod
    def _strip_optional(cls, value: str | None) -> str | None:
        return _clean_optional(value)

    @field_validator("languages")
    @classmethod
    def _clean_languages(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return RoommateProfileUpsert._clean_languages(value)


class RoommateProfileRead(BaseModel):
    """A roommate profile as seen by the caller. ``contact_preference`` is
    null unless the caller owns the profile or the pair has an accepted
    connection. No email, ever."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    display_name: str
    is_me: bool
    city: str
    company: str | None
    start_date: date
    end_date: date
    budget_max_cents: int | None
    sleep_schedule: SleepSchedule | None
    cleanliness: int | None
    guests_preference: GuestsPreference | None
    gender_preference: GenderPreference
    languages: list[str]
    school: str | None
    bio: str | None
    contact_preference: str | None
    contact_visible: bool
    cohort_visible: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime


class RoommateMatch(BaseModel):
    profile: RoommateProfileRead
    score: float
    breakdown: dict[str, float]
    reasons: list[str]
    overlap_days: int


class RoommateMatchesResponse(BaseModel):
    matches: list[RoommateMatch]
    count: int


class ConnectionCreate(BaseModel):
    recipient_id: int
    kind: ConnectionKind
    message: str = Field(default="", max_length=2000)

    @field_validator("message")
    @classmethod
    def _strip_message(cls, value: str) -> str:
        return value.strip()


class ConnectionRespond(BaseModel):
    status: Literal["accepted", "declined"]


class ConnectionBlock(BaseModel):
    """Block a user outright (no prior connection needed). ``kind`` only
    decides which row records the block; a block stops both kinds."""

    user_id: int
    kind: ConnectionKind = "friend"


class ConnectionRead(BaseModel):
    id: int
    requester_id: int
    recipient_id: int
    other_user_id: int
    other_name: str
    direction: Literal["sent", "received"]
    kind: ConnectionKind
    message: str
    status: ConnectionStatus
    created_at: datetime
    updated_at: datetime


class ConnectionsResponse(BaseModel):
    sent: list[ConnectionRead]
    received: list[ConnectionRead]


class CohortMember(BaseModel):
    user_id: int
    display_name: str
    is_me: bool
    company: str | None
    school: str | None
    start_date: date
    end_date: date


class CohortPostCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)
    event_date: date | None = None

    @field_validator("title", "body")
    @classmethod
    def _strip_required(cls, value: str) -> str:
        return _clean_required(value, "field")


class CohortPostRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    author_id: int
    author_name: str
    is_mine: bool
    city: str
    season: str
    title: str
    body: str
    event_date: date | None
    created_at: datetime


class CohortResponse(BaseModel):
    city: str
    season: str
    members: list[CohortMember]
    member_count: int
    posts: list[CohortPostRead]
    post_count: int


class CohortPostsResponse(BaseModel):
    posts: list[CohortPostRead]
    count: int
