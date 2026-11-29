"""Bad-match flags (owner directive, sheet rows 303 + 304,
2026-11-23).

Ryan's words: "The system should also log bad matches. If
more than 5 users click not a good match for the same results
of a model number they input, that result should be excluded
from being able to be shown for that particular search."

One row per (user, searched model number, result) — a user
counts once per pair. The lookup counts distinct users per
pair and stops showing a result for a search once five
distinct users have flagged it (the count in Ryan's worked
example).

Revision ID: 0119_catalog_bad_matches
Revises: 0118_dealer_preferred
Create Date: 2026-11-23
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0119_catalog_bad_matches"
down_revision = "0118_dealer_preferred"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "catalog_bad_matches",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id"),
            nullable=False,
        ),
        sa.Column("query_key", sa.String(200), nullable=False),
        sa.Column("result_key", sa.String(500), nullable=False),
        sa.Column(
            "result_brand", sa.String(200), nullable=False, server_default=""
        ),
        sa.Column(
            "result_model", sa.String(200), nullable=False, server_default=""
        ),
        sa.Column("result_name", sa.String(400), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "user_id",
            "query_key",
            "result_key",
            name="uq_bad_match_user_query_result",
        ),
    )
    op.create_index(
        "ix_catalog_bad_matches_user_id",
        "catalog_bad_matches",
        ["user_id"],
    )
    op.create_index(
        "ix_catalog_bad_matches_query_key",
        "catalog_bad_matches",
        ["query_key"],
    )
    op.create_index(
        "ix_catalog_bad_matches_result_key",
        "catalog_bad_matches",
        ["result_key"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_catalog_bad_matches_result_key",
        table_name="catalog_bad_matches",
    )
    op.drop_index(
        "ix_catalog_bad_matches_query_key",
        table_name="catalog_bad_matches",
    )
    op.drop_index(
        "ix_catalog_bad_matches_user_id",
        table_name="catalog_bad_matches",
    )
    op.drop_table("catalog_bad_matches")
