"""referral chain + CPT employer database: referral_pledges,
referral_requests, cpt_reports

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-14

"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


# As in 0002-0009: on a fresh database 0001's create_all() already built
# these from the current models, so every step checks first and only
# creates tables on a pre-existing database that predates referrals.
def _inspector():
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def upgrade() -> None:
    if not _has_table("referral_pledges"):
        op.create_table(
            "referral_pledges",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("company", sa.String(length=200), nullable=False),
            sa.Column("company_normalized", sa.String(length=200), nullable=False),
            sa.Column("role_area", sa.String(length=100), nullable=False),
            sa.Column("slots_total", sa.Integer(), nullable=False),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.CheckConstraint(
                "slots_total >= 1", name="ck_referral_pledges_slots_total"
            ),
        )
        op.create_index("ix_referral_pledges_user_id", "referral_pledges", ["user_id"])
        op.create_index(
            "ix_referral_pledges_company_normalized",
            "referral_pledges",
            ["company_normalized"],
        )
        op.create_index(
            "ix_referral_pledges_is_active", "referral_pledges", ["is_active"]
        )

    if not _has_table("referral_requests"):
        op.create_table(
            "referral_requests",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "requester_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "pledge_id",
                sa.Integer(),
                sa.ForeignKey("referral_pledges.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("resume_url", sa.String(length=500), nullable=True),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.CheckConstraint(
                "status IN ('pending', 'accepted', 'declined', 'completed')",
                name="ck_referral_requests_status",
            ),
        )
        op.create_index(
            "ix_referral_requests_requester_id", "referral_requests", ["requester_id"]
        )
        op.create_index(
            "ix_referral_requests_pledge_id", "referral_requests", ["pledge_id"]
        )
        op.create_index("ix_referral_requests_status", "referral_requests", ["status"])

    if not _has_table("cpt_reports"):
        op.create_table(
            "cpt_reports",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("contributor_hash", sa.String(length=64), nullable=False),
            sa.Column("company_normalized", sa.String(length=200), nullable=False),
            sa.Column("company_display", sa.String(length=200), nullable=False),
            sa.Column("cpt_accepted", sa.Boolean(), nullable=False),
            sa.Column("opt_accepted", sa.Boolean(), nullable=True),
            sa.Column("season", sa.String(length=20), nullable=False),
            sa.Column("school_type", sa.String(length=40), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint(
                "contributor_hash",
                "company_normalized",
                "season",
                name="uq_cpt_reports_contributor_company_season",
            ),
        )
        op.create_index(
            "ix_cpt_reports_contributor_hash", "cpt_reports", ["contributor_hash"]
        )
        op.create_index(
            "ix_cpt_reports_company_normalized", "cpt_reports", ["company_normalized"]
        )
        op.create_index("ix_cpt_reports_season", "cpt_reports", ["season"])


def downgrade() -> None:
    for table in ("cpt_reports", "referral_requests", "referral_pledges"):
        if _has_table(table):
            op.drop_table(table)
