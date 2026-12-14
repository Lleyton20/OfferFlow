from datetime import datetime
from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

_ISO_DATE = r"^\d{4}-\d{2}-\d{2}$"


class SyncEventIn(BaseModel):
    """One sync event from a producer (extension, webhook, script, ...).

    ``role`` may be omitted when the producer only knows the company; the sync
    engine then matches only if the user has exactly one recent application
    there, and refuses (``blocked``) rather than guessing otherwise.
    """

    company: str = Field(min_length=1, max_length=200)
    role: str | None = Field(default=None, max_length=300)
    status: str | None = Field(default=None, max_length=60)
    event_type: str = Field(default="status_update", max_length=60)
    source: str = Field(default="api", max_length=40)
    idempotency_key: str | None = Field(default=None, max_length=200)
    job_url: str | None = Field(default=None, max_length=2000)
    location: str | None = Field(default=None, max_length=300)
    date_applied: str | None = Field(default=None, pattern=_ISO_DATE)
    deadline: str | None = Field(default=None, pattern=_ISO_DATE)
    notes: str | None = Field(default=None, max_length=5000)
    force: bool = False


class SyncResultRead(BaseModel):
    outcome: str  # created/updated/merged/noop/blocked/duplicate
    detail: str
    application_id: int | None
    company: str | None
    role: str | None
    # The application's status after the event (the requested status when no
    # application was matched).
    status: str | None
    sync_event_id: int | None
    prior_outcome: str | None = None


class SyncEventsResponse(BaseModel):
    results: list[SyncResultRead]


class SyncImportRequest(BaseModel):
    format: Literal["csv", "json"]
    content: str = Field(min_length=1, max_length=2_000_000)


class SyncImportResponse(BaseModel):
    results: list[SyncResultRead]
    errors: list[dict]
    summary: dict[str, int]


class EmailSyncRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    subject: str = Field(default="", max_length=1000)
    body: str = Field(default="", max_length=100_000)
    # JSON key is "from" (as in an email header); "sender" is also accepted.
    sender: str | None = Field(
        default=None,
        max_length=500,
        validation_alias=AliasChoices("from", "sender"),
        serialization_alias="from",
    )
    idempotency_key: str | None = Field(default=None, max_length=200)
    force: bool = False


class ParsedEmailRead(BaseModel):
    event_type: str
    company: str | None
    role: str | None
    status: str | None
    deadline: str | None
    confidence: float
    matched_signals: list[str]


class EmailSyncResponse(BaseModel):
    parse: ParsedEmailRead
    # Null only on a dry run; a non-recruiting email returns a blocked result.
    result: SyncResultRead | None
    dry_run: bool


class SyncEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    idempotency_key: str
    source: str
    event_type: str
    company: str | None
    role: str | None
    status: str | None
    outcome: str
    detail: str | None
    application_id: int | None
    created_at: datetime


class GmailStatusRead(BaseModel):
    """Gmail connector state for the Sync page card.

    ``configured`` is the server-level env gate: false means the operator
    has not set the Google OAuth variables (docs/gmail-sync.md) and the
    connector is inert. Token material is never included.
    """

    configured: bool
    connected: bool
    email_address: str | None = None
    last_synced_at: datetime | None = None
    last_sync_counts: dict | None = None
    last_sync_error: str | None = None


class GmailConnectRead(BaseModel):
    authorization_url: str


class GmailSyncRead(BaseModel):
    status: GmailStatusRead
    counts: dict


class GmailDisconnectRead(BaseModel):
    disconnected: bool
