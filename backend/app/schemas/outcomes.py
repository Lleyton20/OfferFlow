import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

OutcomeType = Literal["offer", "internship"]
OutcomeStatus = Literal["visible", "flagged", "hidden"]

_SEASON_RE = re.compile(r"^(Spring|Summer|Fall|Winter) \d{4}$")


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class OutcomeWinWrite(BaseModel):
    """Create/edit payload. Editing sends the full payload (the form is
    prefilled), so one schema covers both."""

    display_name: str | None = Field(default=None, max_length=80)
    is_anonymous: bool = False
    school: str = Field(min_length=1, max_length=120)
    company: str = Field(min_length=1, max_length=120)
    role: str = Field(min_length=1, max_length=120)
    season: str = Field(max_length=20)
    outcome_type: OutcomeType = "offer"
    note: str | None = Field(default=None, max_length=280)

    @field_validator("display_name", "note", mode="before")
    @classmethod
    def _strip_optional(cls, value: object) -> object:
        return _clean(value) if isinstance(value, str) else value

    @field_validator("school", "company", "role", mode="before")
    @classmethod
    def _strip_required(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("season", mode="before")
    @classmethod
    def _validate_season(cls, value: object) -> object:
        if isinstance(value, str):
            # Normalize "summer  2027" -> "Summer 2027" before checking.
            value = " ".join(value.strip().split()).title()
            if not _SEASON_RE.match(value):
                raise ValueError('Season must look like "Summer 2027"')
        return value

    @model_validator(mode="after")
    def _name_unless_anonymous(self) -> "OutcomeWinWrite":
        if self.is_anonymous:
            # Never store a name the owner asked to hide.
            self.display_name = None
        elif not self.display_name:
            raise ValueError("Add a display name, or post anonymously")
        return self


class OutcomeWinPublic(BaseModel):
    """What the public wall shows. No user id, no email, and no name at
    all for anonymous posts."""

    id: int
    display_name: str | None
    is_anonymous: bool
    school: str
    company: str
    role: str
    season: str
    outcome_type: OutcomeType
    note: str | None
    created_at: datetime


class OutcomeWinMine(OutcomeWinPublic):
    """The owner's own view, including moderation status so a flagged or
    hidden post is explained instead of silently vanishing."""

    status: OutcomeStatus
    updated_at: datetime


class OutcomeListResponse(BaseModel):
    items: list[OutcomeWinPublic]
    count: int


class OutcomeFlagRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=280)

    @field_validator("reason", mode="before")
    @classmethod
    def _strip_reason(cls, value: object) -> object:
        return _clean(value) if isinstance(value, str) else value


class OutcomeFlagResult(BaseModel):
    id: int
    status: Literal["flagged"]
