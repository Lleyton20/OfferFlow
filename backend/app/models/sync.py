from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SyncEvent(Base):
    """One automatic-sync event applied (or refused) for a user: the audit log.

    Every producer — pasted email, CSV/JSON import, extension, webhook, or a
    future mailbox connector — funnels through ``sync_service.apply_sync_event``,
    which writes exactly one of these rows per distinct event. The
    ``(user_id, idempotency_key)`` unique constraint is what makes replays safe:
    a producer that retries with the same key gets the original outcome back
    instead of applying the event twice.

    ``company``/``role``/``status`` are nullable because a refused event may not
    have identified all three (e.g. a rejection email whose company could not be
    determined is still logged, with outcome ``blocked``).
    """

    __tablename__ = "sync_events"
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_sync_event_user_idempotency"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    idempotency_key: Mapped[str] = mapped_column(String, nullable=False, index=True)
    # Where the event came from: "email", "csv_import", "json_import",
    # "extension", "webhook", "api", ...
    source: Mapped[str] = mapped_column(String, nullable=False, default="api")
    # What kind of event: "confirmation", "oa_invite", "interview_invite",
    # "offer", "rejection", "status_update", "import_row", ...
    event_type: Mapped[str] = mapped_column(String, nullable=False, default="status_update")
    company: Mapped[str | None] = mapped_column(String, nullable=True)
    role: Mapped[str | None] = mapped_column(String, nullable=True)
    # The status the event asked for (canonical stage name when recognized).
    status: Mapped[str | None] = mapped_column(String, nullable=True)
    # created / updated / merged / noop / blocked (duplicate replays return the
    # original row and are reported as "duplicate" without writing a new row).
    outcome: Mapped[str] = mapped_column(String, nullable=False, index=True)
    detail: Mapped[str | None] = mapped_column(String, nullable=True)
    # SET NULL so the audit log survives the user deleting the application.
    application_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("applications.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )
