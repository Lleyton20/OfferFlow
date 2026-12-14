"""automatic sync engine: application deadline/last_synced_at, sync_events log

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-14

"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


# As in 0002-0004: on a fresh database 0001's create_all() already built these
# from the current models, so every step checks first and only alters a
# pre-existing database that predates the sync engine.
def _inspector():
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def _columns(table: str) -> set[str]:
    return {c["name"] for c in _inspector().get_columns(table)}


def upgrade() -> None:
    application_columns = _columns("applications")
    if "deadline" not in application_columns:
        op.add_column("applications", sa.Column("deadline", sa.String(), nullable=True))
    if "last_synced_at" not in application_columns:
        op.add_column(
            "applications",
            sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        )

    if not _has_table("sync_events"):
        op.create_table(
            "sync_events",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("idempotency_key", sa.String(), nullable=False),
            sa.Column("source", sa.String(), nullable=False, server_default="api"),
            sa.Column("event_type", sa.String(), nullable=False, server_default="status_update"),
            sa.Column("company", sa.String(), nullable=True),
            sa.Column("role", sa.String(), nullable=True),
            sa.Column("status", sa.String(), nullable=True),
            sa.Column("outcome", sa.String(), nullable=False),
            sa.Column("detail", sa.String(), nullable=True),
            sa.Column(
                "application_id",
                sa.Integer(),
                sa.ForeignKey("applications.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("created_at", sa.DateTime(timezone=True)),
            sa.UniqueConstraint(
                "user_id", "idempotency_key", name="uq_sync_event_user_idempotency"
            ),
        )
        op.create_index("ix_sync_events_user_id", "sync_events", ["user_id"])
        op.create_index("ix_sync_events_idempotency_key", "sync_events", ["idempotency_key"])
        op.create_index("ix_sync_events_outcome", "sync_events", ["outcome"])
        op.create_index("ix_sync_events_application_id", "sync_events", ["application_id"])
        op.create_index("ix_sync_events_created_at", "sync_events", ["created_at"])


def downgrade() -> None:
    if _has_table("sync_events"):
        op.drop_table("sync_events")
    application_columns = _columns("applications")
    with op.batch_alter_table("applications") as batch:
        if "last_synced_at" in application_columns:
            batch.drop_column("last_synced_at")
        if "deadline" in application_columns:
            batch.drop_column("deadline")
