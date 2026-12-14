from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.job import JobPostingRead

SkipReason = Literal[
    "not_my_track",
    "location",
    "company",
    "sponsorship_concern",
    "already_applied_elsewhere",
    "other",
]


class StayScoreRead(BaseModel):
    """Company Stay Score for one card; score is null when the company is
    not in the H-1B dataset — never guessed (see api/stay_score.py)."""

    score: int | None
    label: str
    evidence: str | None


class ProjectPick(BaseModel):
    name: str
    reason: str


class FlowCard(BaseModel):
    job: JobPostingRead
    score: float
    reasons: list[str]
    stay_score: StayScoreRead
    project_picks: list[ProjectPick]
    # Set instead of picks when no projects could be read from the user's
    # resume: an honest prompt, never invented project names.
    projects_prompt: str | None
    # Deterministic template draft from real profile fields, or the user's
    # own edited text when draft_edited is true. Always labeled a draft in
    # the UI: edit before use, never auto-submitted anywhere.
    draft_answer: str
    draft_edited: bool


class SkipReasonOption(BaseModel):
    value: SkipReason
    label: str


class FlowQueue(BaseModel):
    fresh_window_days: int
    generated_at: datetime
    skip_reasons: list[SkipReasonOption]
    items: list[FlowCard]


class FlowApproveResult(BaseModel):
    application_id: int
    apply_url: str
    already_approved: bool


class FlowSkipRequest(BaseModel):
    reason: SkipReason


class FlowSkipResult(BaseModel):
    job_id: int
    status: Literal["skipped"]
    reason: SkipReason


class FlowDraftUpdate(BaseModel):
    draft_text: str = Field(min_length=1, max_length=4000)


class FlowDraftResult(BaseModel):
    job_id: int
    draft_text: str
    draft_edited: bool
