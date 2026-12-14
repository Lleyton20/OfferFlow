"""intelligence: news_items, alert_rules, opportunities

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-14

"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


# As in 0002-0007: on a fresh database 0001's create_all() already built
# these from the current models, so every step checks first and only
# creates tables on a pre-existing database that predates intelligence.
def _inspector():
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def upgrade() -> None:
    if not _has_table("news_items"):
        op.create_table(
            "news_items",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("source", sa.String(length=80), nullable=False),
            sa.Column("external_id", sa.String(length=120), nullable=False),
            sa.Column("title", sa.Text(), nullable=False),
            sa.Column("url", sa.String(length=1000), nullable=False),
            sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("category", sa.String(length=40), nullable=False),
            sa.Column("summary", sa.Text(), nullable=False),
            sa.Column("who_affected", sa.JSON(), nullable=False),
            sa.Column("effective_date", sa.Date(), nullable=True),
            sa.Column("raw_abstract", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True)),
            sa.Column("updated_at", sa.DateTime(timezone=True)),
            sa.UniqueConstraint("external_id", name="uq_news_items_external_id"),
            sa.CheckConstraint(
                "category IN ('cpt', 'opt', 'stem-opt', 'h1b', 'f1-status', "
                "'visa-bulletin', 'policy')",
                name="ck_news_items_category",
            ),
        )
        op.create_index("ix_news_items_source", "news_items", ["source"])
        op.create_index("ix_news_items_external_id", "news_items", ["external_id"])
        op.create_index("ix_news_items_published_at", "news_items", ["published_at"])
        op.create_index("ix_news_items_category", "news_items", ["category"])

    if not _has_table("alert_rules"):
        op.create_table(
            "alert_rules",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("track", sa.String(length=20), nullable=True),
            sa.Column("f1_open_only", sa.Boolean(), nullable=False),
            sa.Column("keywords", sa.JSON(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True)),
            sa.Column("updated_at", sa.DateTime(timezone=True)),
            sa.CheckConstraint(
                "track IS NULL OR track IN ('swe', 'ds', 'ml', 'security', 'pm')",
                name="ck_alert_rules_track",
            ),
        )
        op.create_index("ix_alert_rules_user_id", "alert_rules", ["user_id"])
        op.create_index("ix_alert_rules_is_active", "alert_rules", ["is_active"])

    if not _has_table("opportunities"):
        op.create_table(
            "opportunities",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("kind", sa.String(length=20), nullable=False),
            sa.Column("name", sa.String(length=200), nullable=False),
            sa.Column("org", sa.String(length=200), nullable=False),
            sa.Column("url", sa.String(length=1000), nullable=False),
            sa.Column("deadline", sa.Date(), nullable=True),
            sa.Column("deadline_note", sa.String(length=300), nullable=True),
            sa.Column("eligibility", sa.JSON(), nullable=False),
            sa.Column("amount", sa.String(length=120), nullable=True),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True)),
            sa.Column("updated_at", sa.DateTime(timezone=True)),
            sa.UniqueConstraint("url", name="uq_opportunities_url"),
            sa.CheckConstraint(
                "kind IN ('scholarship', 'fellowship', 'hackathon')",
                name="ck_opportunities_kind",
            ),
        )
        op.create_index("ix_opportunities_kind", "opportunities", ["kind"])
        op.create_index("ix_opportunities_deadline", "opportunities", ["deadline"])
        op.create_index("ix_opportunities_is_active", "opportunities", ["is_active"])


def downgrade() -> None:
    for table in ("opportunities", "alert_rules", "news_items"):
        if _has_table(table):
            op.drop_table(table)
