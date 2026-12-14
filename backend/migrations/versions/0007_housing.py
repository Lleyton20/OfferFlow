"""housing: housing_listings, roommate_profiles, connection_requests, cohort_posts

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-14

"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


# As in 0002-0006: on a fresh database 0001's create_all() already built
# these from the current models, so every step checks first and only
# creates tables on a pre-existing database that predates housing.
def _inspector():
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def upgrade() -> None:
    if not _has_table("housing_listings"):
        op.create_table(
            "housing_listings",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "owner_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False
            ),
            sa.Column("city", sa.String(length=120), nullable=False),
            sa.Column("neighborhood", sa.String(length=120), nullable=True),
            sa.Column("listing_type", sa.String(length=20), nullable=False),
            sa.Column("price_cents", sa.Integer(), nullable=False),
            sa.Column("available_from", sa.Date(), nullable=False),
            sa.Column("available_to", sa.Date(), nullable=True),
            sa.Column("furnished", sa.Boolean(), nullable=False),
            sa.Column("transit_notes", sa.String(length=500), nullable=True),
            sa.Column("photo_url", sa.String(length=1000), nullable=True),
            sa.Column("contact_preference", sa.String(length=300), nullable=True),
            sa.Column("contact_public", sa.Boolean(), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True)),
            sa.Column("updated_at", sa.DateTime(timezone=True)),
            sa.CheckConstraint(
                "listing_type IN ('sublet', 'room', 'apartment')",
                name="ck_housing_listings_type",
            ),
            sa.CheckConstraint(
                "price_cents > 0", name="ck_housing_listings_price_positive"
            ),
        )
        op.create_index("ix_housing_listings_owner_id", "housing_listings", ["owner_id"])
        op.create_index("ix_housing_listings_city", "housing_listings", ["city"])
        op.create_index(
            "ix_housing_listings_listing_type", "housing_listings", ["listing_type"]
        )
        op.create_index(
            "ix_housing_listings_price_cents", "housing_listings", ["price_cents"]
        )
        op.create_index("ix_housing_listings_is_active", "housing_listings", ["is_active"])

    if not _has_table("roommate_profiles"):
        op.create_table(
            "roommate_profiles",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id"),
                nullable=False,
                unique=True,
            ),
            sa.Column("display_name", sa.String(length=120), nullable=True),
            sa.Column("city", sa.String(length=120), nullable=False),
            sa.Column("company", sa.String(length=200), nullable=True),
            sa.Column("start_date", sa.Date(), nullable=False),
            sa.Column("end_date", sa.Date(), nullable=False),
            sa.Column("budget_max_cents", sa.Integer(), nullable=True),
            sa.Column("sleep_schedule", sa.String(length=20), nullable=True),
            sa.Column("cleanliness", sa.Integer(), nullable=True),
            sa.Column("guests_preference", sa.String(length=20), nullable=True),
            sa.Column("gender_preference", sa.String(length=20), nullable=False),
            sa.Column("languages", sa.JSON(), nullable=False),
            sa.Column("school", sa.String(length=200), nullable=True),
            sa.Column("bio", sa.Text(), nullable=True),
            sa.Column("contact_preference", sa.String(length=300), nullable=True),
            sa.Column("cohort_visible", sa.Boolean(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True)),
            sa.Column("updated_at", sa.DateTime(timezone=True)),
            sa.CheckConstraint(
                "cleanliness IS NULL OR (cleanliness >= 1 AND cleanliness <= 5)",
                name="ck_roommate_profiles_cleanliness",
            ),
            sa.CheckConstraint(
                "sleep_schedule IS NULL OR sleep_schedule IN "
                "('early_bird', 'night_owl', 'flexible')",
                name="ck_roommate_profiles_sleep_schedule",
            ),
            sa.CheckConstraint(
                "guests_preference IS NULL OR guests_preference IN "
                "('frequent', 'occasional', 'rare', 'no_guests')",
                name="ck_roommate_profiles_guests_preference",
            ),
            sa.CheckConstraint(
                "gender_preference IN ('any', 'female', 'male', 'nonbinary')",
                name="ck_roommate_profiles_gender_preference",
            ),
        )
        op.create_index("ix_roommate_profiles_user_id", "roommate_profiles", ["user_id"])
        op.create_index("ix_roommate_profiles_city", "roommate_profiles", ["city"])
        op.create_index(
            "ix_roommate_profiles_cohort_visible",
            "roommate_profiles",
            ["cohort_visible"],
        )
        op.create_index(
            "ix_roommate_profiles_is_active", "roommate_profiles", ["is_active"]
        )

    if not _has_table("connection_requests"):
        op.create_table(
            "connection_requests",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "requester_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False
            ),
            sa.Column(
                "recipient_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False
            ),
            sa.Column("kind", sa.String(length=20), nullable=False),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True)),
            sa.Column("updated_at", sa.DateTime(timezone=True)),
            sa.UniqueConstraint(
                "requester_id",
                "recipient_id",
                "kind",
                name="uq_connection_requests_pair_kind",
            ),
            sa.CheckConstraint(
                "kind IN ('roommate', 'friend')", name="ck_connection_requests_kind"
            ),
            sa.CheckConstraint(
                "status IN ('pending', 'accepted', 'declined', 'blocked')",
                name="ck_connection_requests_status",
            ),
            sa.CheckConstraint(
                "requester_id != recipient_id",
                name="ck_connection_requests_not_self",
            ),
        )
        op.create_index(
            "ix_connection_requests_requester_id",
            "connection_requests",
            ["requester_id"],
        )
        op.create_index(
            "ix_connection_requests_recipient_id",
            "connection_requests",
            ["recipient_id"],
        )
        op.create_index(
            "ix_connection_requests_status", "connection_requests", ["status"]
        )

    if not _has_table("cohort_posts"):
        op.create_table(
            "cohort_posts",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "author_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False
            ),
            sa.Column("city", sa.String(length=120), nullable=False),
            sa.Column("season", sa.String(length=20), nullable=False),
            sa.Column("title", sa.String(length=200), nullable=False),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("event_date", sa.Date(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True)),
        )
        op.create_index("ix_cohort_posts_author_id", "cohort_posts", ["author_id"])
        op.create_index("ix_cohort_posts_city", "cohort_posts", ["city"])
        op.create_index("ix_cohort_posts_season", "cohort_posts", ["season"])


def downgrade() -> None:
    for table in (
        "cohort_posts",
        "connection_requests",
        "roommate_profiles",
        "housing_listings",
    ):
        if _has_table(table):
            op.drop_table(table)
