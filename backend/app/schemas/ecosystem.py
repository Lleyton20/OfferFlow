from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

# The six ecosystem tracks; mirrors EcosystemTrack in
# frontend/src/data/ecosystem.ts. Roadmap ids currently equal track ids,
# but roadmap_id/step_id are accepted as free slugs so frontend content
# can add roadmaps/steps without a backend change.
TRACKS = ("swe", "data-science", "ml-ai", "security", "product", "f1-visa")
EcosystemTrack = Literal["swe", "data-science", "ml-ai", "security", "product", "f1-visa"]

MentorRequestStatus = Literal["pending", "accepted", "declined"]


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class RoadmapStepProgress(BaseModel):
    roadmap_id: str
    step_id: str
    completed_at: datetime


class RoadmapProgressResponse(BaseModel):
    """All of the current user's completed steps, plus per-roadmap counts.
    Totals/percentages are the frontend's job — it owns the step lists."""

    progress: list[RoadmapStepProgress]
    counts: dict[str, int]
    total_completed: int


class RoadmapStepUpdate(BaseModel):
    completed: bool


class RoadmapStepUpdateResponse(BaseModel):
    roadmap_id: str
    step_id: str
    completed: bool
    completed_at: datetime | None


class MentorProfileUpsert(BaseModel):
    """Create-or-update payload for the caller's own mentor profile."""

    display_name: str = Field(min_length=1, max_length=120)
    school_or_company: str | None = Field(default=None, max_length=200)
    tracks: list[EcosystemTrack] = Field(min_length=1, max_length=len(TRACKS))
    identities: list[str] = Field(default_factory=list, max_length=10)
    f1_experience: bool = False
    contact_preference: str | None = Field(default=None, max_length=300)
    bio: str | None = Field(default=None, max_length=1000)
    is_active: bool = True

    @field_validator("display_name")
    @classmethod
    def _strip_display_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("display_name must not be blank")
        return cleaned

    @field_validator("school_or_company", "contact_preference", "bio")
    @classmethod
    def _strip_optional(cls, value: str | None) -> str | None:
        return _clean_optional(value)

    @field_validator("tracks")
    @classmethod
    def _dedupe_tracks(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))

    @field_validator("identities")
    @classmethod
    def _clean_identities(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            text = item.strip()
            if not text:
                continue
            if len(text) > 60:
                raise ValueError("each identity must be at most 60 characters")
            if text not in cleaned:
                cleaned.append(text)
        return cleaned


class MentorProfileRead(BaseModel):
    """Public mentor listing. Deliberately has no email and no user_id:
    ``contact_preference`` (mentor-written free text) is the only way to
    reach a mentor that the API exposes. ``is_me`` marks the caller's own
    profile so the UI can offer edit/deactivate instead of "request"."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    display_name: str
    school_or_company: str | None
    tracks: list[str]
    identities: list[str]
    f1_experience: bool
    contact_preference: str | None
    bio: str | None
    is_active: bool
    is_me: bool = False
    created_at: datetime
    updated_at: datetime


class MentorListResponse(BaseModel):
    mentors: list[MentorProfileRead]
    count: int


class MentorRequestCreate(BaseModel):
    message: str = Field(min_length=1, max_length=2000)

    @field_validator("message")
    @classmethod
    def _strip_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("message must not be blank")
        return cleaned


class MentorRequestRead(BaseModel):
    """One mentorship request as seen by either side. Names only — no
    email addresses for requester or mentor."""

    id: int
    mentor_profile_id: int
    mentor_display_name: str
    requester_name: str
    direction: Literal["sent", "received"]
    message: str
    status: MentorRequestStatus
    created_at: datetime
    updated_at: datetime


class MentorRequestsResponse(BaseModel):
    sent: list[MentorRequestRead]
    received: list[MentorRequestRead]


class MentorRequestUpdate(BaseModel):
    status: Literal["accepted", "declined"]
