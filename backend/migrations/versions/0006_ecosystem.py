"""ecosystem hub: roadmap_progress, mentor_profiles, mentor_requests

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-14

"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


# As in 0002-0005: on a fresh database 0001's create_all() already built
# these from the current models, so every step checks first and only
# creates tables on a pre-existing database that predates the ecosystem hub.
def _inspector():
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def upgrade() -> None:
    if not _has_table("roadmap_progress"):
        op.create_table(
            "roadmap_progress",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("roadmap_id", sa.String(length=64), nullable=False),
            sa.Column("step_id", sa.String(length=128), nullable=False),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint(
                "user_id",
                "roadmap_id",
                "step_id",
                name="uq_roadmap_progress_user_roadmap_step",
            ),
        )
        op.create_index("ix_roadmap_progress_user_id", "roadmap_progress", ["user_id"])
        op.create_index("ix_roadmap_progress_roadmap_id", "roadmap_progress", ["roadmap_id"])

    if not _has_table("mentor_profiles"):
        op.create_table(
            "mentor_profiles",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id"),
                nullable=False,
                unique=True,
            ),
            sa.Column("display_name", sa.String(length=120), nullable=False),
            sa.Column("school_or_company", sa.String(length=200), nullable=True),
            sa.Column("tracks", sa.JSON(), nullable=False),
            sa.Column("identities", sa.JSON(), nullable=False),
            sa.Column("f1_experience", sa.Boolean(), nullable=False),
            sa.Column("contact_preference", sa.String(length=300), nullable=True),
            sa.Column("bio", sa.Text(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True)),
            sa.Column("updated_at", sa.DateTime(timezone=True)),
        )
        op.create_index("ix_mentor_profiles_user_id", "mentor_profiles", ["user_id"])
        op.create_index("ix_mentor_profiles_is_active", "mentor_profiles", ["is_active"])

    if not _has_table("mentor_requests"):
        op.create_table(
            "mentor_requests",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("requester_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column(
                "mentor_profile_id",
                sa.Integer(),
                sa.ForeignKey("mentor_profiles.id"),
                nullable=False,
            ),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True)),
            sa.Column("updated_at", sa.DateTime(timezone=True)),
            sa.CheckConstraint(
                "status IN ('pending', 'accepted', 'declined')",
                name="ck_mentor_requests_status",
            ),
        )
        op.create_index("ix_mentor_requests_requester_id", "mentor_requests", ["requester_id"])
        op.create_index(
            "ix_mentor_requests_mentor_profile_id", "mentor_requests", ["mentor_profile_id"]
        )
        op.create_index("ix_mentor_requests_status", "mentor_requests", ["status"])


def downgrade() -> None:
    # Children first so foreign keys never block the drops.
    for table in ("mentor_requests", "mentor_profiles", "roadmap_progress"):
        if _has_table(table):
            op.drop_table(table)
