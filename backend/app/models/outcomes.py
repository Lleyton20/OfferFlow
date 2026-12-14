from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class OutcomeWin(Base):
    """An opt-in public win on the Outcomes Wall.

    A row exists only because its owner chose to share it — nothing is
    copied from their tracked applications automatically. ``status`` is
    the moderation state: ``visible`` (approved and shown publicly),
    ``flagged`` (a signed-in user reported it; hidden pending review),
    or ``hidden`` (a moderator removed it). See docs/outcomes-wall.md
    for how flagged rows are reviewed.
    """

    __tablename__ = "outcome_wins"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Null when the owner chose to post anonymously — the name is not
    # stored at all in that case, so it can never leak through the API.
    display_name: Mapped[str | None] = mapped_column(String, nullable=True)
    is_anonymous: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    school: Mapped[str] = mapped_column(String, nullable=False)
    company: Mapped[str] = mapped_column(String, nullable=False)
    role: Mapped[str] = mapped_column(String, nullable=False)
    season: Mapped[str] = mapped_column(String, nullable=False)  # e.g. "Summer 2027"
    # offer | internship — wins only, no interview-stage posts.
    outcome_type: Mapped[str] = mapped_column(String, nullable=False, default="offer")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # visible | flagged | hidden
    status: Mapped[str] = mapped_column(String, nullable=False, default="visible", index=True)
    flag_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    flag_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
