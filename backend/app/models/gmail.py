from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class GmailConnection(Base):
    """One user's opt-in Gmail connector grant (see docs/gmail-sync.md).

    Only OAuth tokens (Fernet-encrypted at rest, never plaintext), the
    connected address, and sync bookkeeping live here. Message subjects and
    bodies are parsed in memory during a sync and are never stored — the
    sync_events audit log keeps only the extracted company/role/status.

    One row per user: reconnecting replaces the grant in place, and
    disconnecting deletes the row (after a best-effort revoke at Google).
    """

    __tablename__ = "gmail_connections"
    __table_args__ = (UniqueConstraint("user_id", name="uq_gmail_connection_user"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    email_address: Mapped[str] = mapped_column(String, nullable=False)
    # Fernet ciphertext (app/services/token_crypto.py). The refresh token is
    # the long-lived credential; the access token is cached until it expires
    # so a sync does not need a token round-trip every time.
    encrypted_refresh_token: Mapped[str] = mapped_column(Text, nullable=False)
    encrypted_access_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    access_token_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # The granted scope string as Google reported it; only gmail.readonly is
    # ever requested (app/services/gmail_service.py).
    scope: Mapped[str] = mapped_column(String, nullable=False)
    # Gmail History API cursor. Null until the first sync completes its
    # initial bounded search; a 404 from history.list (cursor expired)
    # falls back to that same bounded search, which idempotency makes safe.
    history_id: Mapped[str | None] = mapped_column(String, nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Outcome counts of the most recent sync, e.g.
    # {"messages_seen": 12, "ignored": 9, "created": 2, "updated": 1, ...}.
    last_sync_counts: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Generic, user-safe description of the last sync failure (never a token,
    # message body, or raw Google response). Null after a successful sync.
    last_sync_error: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
