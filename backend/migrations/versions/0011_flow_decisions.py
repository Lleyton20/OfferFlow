"""flow agent approval queue: flow_decisions

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-14

"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


# As in 0002-0010: on a fresh database 0001's create_all() already built
# this from the current models, so check first and only create the table
# on a pre-existing database that predates the Flow Agent.
def _has_table(name: str) -> bool:
    return name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if _has_table("flow_decisions"):
        return
    op.create_table(
        "flow_decisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "job_id",
            sa.Integer(),
            sa.ForeignKey("job_postings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("draft_text", sa.Text(), nullable=True),
        sa.Column("skip_reason", sa.String(), nullable=True),
        sa.Column(
            "application_id",
            sa.Integer(),
            sa.ForeignKey("applications.id"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("user_id", "job_id", name="uq_flow_decision_user_job"),
    )
    op.create_index("ix_flow_decisions_user_id", "flow_decisions", ["user_id"])
    op.create_index("ix_flow_decisions_job_id", "flow_decisions", ["job_id"])


def downgrade() -> None:
    if _has_table("flow_decisions"):
        op.drop_table("flow_decisions")
