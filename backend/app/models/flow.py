from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class FlowDecision(Base):
    """A user's Flow Agent decision on one posting.

    A row is created the first time the user touches a card: editing the
    drafted answer leaves it ``pending``; approving or skipping is terminal
    for the queue (the posting never reappears). Skip reasons are kept so
    later queue builds can downrank similar postings.
    """

    __tablename__ = "flow_decisions"
    __table_args__ = (UniqueConstraint("user_id", "job_id", name="uq_flow_decision_user_job"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    job_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("job_postings.id"), nullable=False, index=True
    )
    # pending (draft edited, not decided) | approved | skipped
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    draft_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    skip_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    application_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("applications.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
