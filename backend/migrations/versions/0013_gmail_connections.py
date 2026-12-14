"""gmail connector: gmail_connections

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-14

"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


# As in 0002-0012: on a fresh database 0001's create_all() already built
# this from the current models, so check first and only create the table
# on a pre-existing database that predates the Gmail connector.
def _has_table(name: str) -> bool:
    return name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if _has_table("gmail_connections"):
        return
    op.create_table(
        "gmail_connections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("email_address", sa.String(), nullable=False),
        # Fernet ciphertext only; plaintext tokens are never stored.
        sa.Column("encrypted_refresh_token", sa.Text(), nullable=False),
        sa.Column("encrypted_access_token", sa.Text(), nullable=True),
        sa.Column("access_token_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("scope", sa.String(), nullable=False),
        sa.Column("history_id", sa.String(), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sync_counts", sa.JSON(), nullable=True),
        sa.Column("last_sync_error", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("user_id", name="uq_gmail_connection_user"),
    )
    op.create_index("ix_gmail_connections_user_id", "gmail_connections", ["user_id"])


def downgrade() -> None:
    if _has_table("gmail_connections"):
        op.drop_table("gmail_connections")
