"""notification preferences: notification_preferences

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-14

"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


# As in 0002-0013: on a fresh database 0001's create_all() already built
# this from the current models, so check first and only create the table
# on a pre-existing database that predates notification preferences.
def _has_table(name: str) -> bool:
    return name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if _has_table("notification_preferences"):
        return
    op.create_table(
        "notification_preferences",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("email_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("whatsapp_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("in_app_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "category_deadlines", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
        sa.Column(
            "category_new_matches", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
        sa.Column("category_visa_news", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "category_weekly_summary", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
        sa.Column(
            "category_referral_requests",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "quiet_hours_enabled", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("quiet_hours_start", sa.String(5), nullable=True),
        sa.Column("quiet_hours_end", sa.String(5), nullable=True),
        sa.Column(
            "timezone",
            sa.String(64),
            nullable=False,
            server_default="America/Chicago",
        ),
        # E.164, owner-only; never serialized outside the owner's own
        # authenticated preferences response.
        sa.Column("phone_number", sa.String(16), nullable=True),
        sa.Column(
            "whatsapp_opt_in_status",
            sa.String(20),
            nullable=False,
            server_default="not_opted_in",
        ),
        sa.Column("whatsapp_opted_in_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("user_id", name="uq_notification_preferences_user"),
        sa.CheckConstraint(
            "whatsapp_opt_in_status IN ('not_opted_in', 'pending', 'verified')",
            name="ck_notification_preferences_whatsapp_status",
        ),
    )
    op.create_index(
        "ix_notification_preferences_user_id", "notification_preferences", ["user_id"]
    )


def downgrade() -> None:
    if _has_table("notification_preferences"):
        op.drop_table("notification_preferences")
