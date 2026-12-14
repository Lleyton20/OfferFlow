"""truth engine: truth_consents, outcome_events

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-14

"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


# As in 0002-0007: on a fresh database 0001's create_all() already built
# these from the current models, so every step checks first and only
# creates tables on a pre-existing database that predates the Truth Engine.
def _inspector():
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def upgrade() -> None:
    if not _has_table("truth_consents"):
        op.create_table(
            "truth_consents",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
                unique=True,
            ),
            sa.Column("opted_in", sa.Boolean(), nullable=False),
            sa.Column("share_school_type", sa.Boolean(), nullable=False),
            sa.Column("share_f1", sa.Boolean(), nullable=False),
            sa.Column("school_type", sa.String(length=40), nullable=True),
            sa.Column("f1", sa.Boolean(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_truth_consents_user_id", "truth_consents", ["user_id"])

    if not _has_table("outcome_events"):
        op.create_table(
            "outcome_events",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("company_normalized", sa.String(length=200), nullable=False),
            sa.Column("company_display", sa.String(length=200), nullable=False),
            sa.Column("track", sa.String(length=20), nullable=False),
            sa.Column("season", sa.String(length=20), nullable=False),
            sa.Column("stage_reached", sa.Integer(), nullable=False),
            sa.Column("responded", sa.Boolean(), nullable=False),
            sa.Column("rejected", sa.Boolean(), nullable=False),
            sa.Column("days_to_response", sa.Integer(), nullable=True),
            sa.Column("sponsorship_status", sa.String(length=20), nullable=False),
            sa.Column("school_type", sa.String(length=40), nullable=True),
            sa.Column("f1", sa.Boolean(), nullable=True),
            sa.Column("week_bucket", sa.String(length=10), nullable=False),
            sa.Column("contributor_hash", sa.String(length=64), nullable=False),
            sa.Column("source", sa.String(length=20), nullable=False),
            sa.Column(
                "source_application_id",
                sa.Integer(),
                sa.ForeignKey("applications.id", ondelete="CASCADE"),
                nullable=True,
            ),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint(
                "source_application_id", name="uq_outcome_events_source_application"
            ),
            sa.CheckConstraint(
                "stage_reached >= 0 AND stage_reached <= 5",
                name="ck_outcome_events_stage_reached",
            ),
            sa.CheckConstraint(
                "track IN ('swe', 'ds', 'ml', 'security', 'pm', 'other')",
                name="ck_outcome_events_track",
            ),
            sa.CheckConstraint(
                "sponsorship_status IN "
                "('excluded', 'friendly', 'h1b_history', 'unstated')",
                name="ck_outcome_events_sponsorship_status",
            ),
            sa.CheckConstraint(
                "source IN ('derived', 'sample')", name="ck_outcome_events_source"
            ),
            sa.CheckConstraint(
                "days_to_response IS NULL OR days_to_response >= 0",
                name="ck_outcome_events_days_to_response",
            ),
        )
        op.create_index(
            "ix_outcome_events_company_normalized",
            "outcome_events",
            ["company_normalized"],
        )
        op.create_index("ix_outcome_events_track", "outcome_events", ["track"])
        op.create_index("ix_outcome_events_season", "outcome_events", ["season"])
        op.create_index("ix_outcome_events_f1", "outcome_events", ["f1"])
        op.create_index(
            "ix_outcome_events_contributor_hash",
            "outcome_events",
            ["contributor_hash"],
        )
        op.create_index("ix_outcome_events_source", "outcome_events", ["source"])


def downgrade() -> None:
    for table in ("outcome_events", "truth_consents"):
        if _has_table(table):
            op.drop_table(table)
