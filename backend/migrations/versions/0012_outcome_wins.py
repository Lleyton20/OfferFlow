"""outcomes wall: outcome_wins

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-14

"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


# As in 0002-0011: on a fresh database 0001's create_all() already built
# this from the current models, so check first and only create the table
# on a pre-existing database that predates the Outcomes Wall.
def _has_table(name: str) -> bool:
    return name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if _has_table("outcome_wins"):
        return
    op.create_table(
        "outcome_wins",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("display_name", sa.String(), nullable=True),
        sa.Column("is_anonymous", sa.Boolean(), nullable=False),
        sa.Column("school", sa.String(), nullable=False),
        sa.Column("company", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("season", sa.String(), nullable=False),
        sa.Column("outcome_type", sa.String(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("flag_count", sa.Integer(), nullable=False),
        sa.Column("flag_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_outcome_wins_user_id", "outcome_wins", ["user_id"])
    op.create_index("ix_outcome_wins_status", "outcome_wins", ["status"])


def downgrade() -> None:
    if _has_table("outcome_wins"):
        op.drop_table("outcome_wins")
