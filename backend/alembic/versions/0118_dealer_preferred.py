"""Preferred dealers (owner directive, 2026-11-22).

Ryan's words: "Each dealer should have a star on its
description area labelled 'Preferred dealer'" — and the
starred dealers group at the top of the user's dealer list
and dealer dropdowns, and are the only dealers the Home
dealer widget shows.

One overlay table, mirroring user_dealer_list_hidden
(migration 0069): a row per (user, company) the user has
starred. The mark is computed against the live directory,
never copied from it, and touches nothing else — not the
company row, not items tagged with it, not anyone else's
list.

Revision ID: 0118_dealer_preferred
Revises: 0117_catalog_confirmations
Create Date: 2026-11-22
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0118_dealer_preferred"
down_revision = "0117_catalog_confirmations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_dealer_preferred",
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
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("dealer_companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "user_id", "company_id", name="uq_dealer_preferred_user_company"
        ),
    )
    op.create_index(
        "ix_user_dealer_preferred_user_id",
        "user_dealer_preferred",
        ["user_id"],
    )
    op.create_index(
        "ix_user_dealer_preferred_company_id",
        "user_dealer_preferred",
        ["company_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_user_dealer_preferred_company_id",
        table_name="user_dealer_preferred",
    )
    op.drop_index(
        "ix_user_dealer_preferred_user_id",
        table_name="user_dealer_preferred",
    )
    op.drop_table("user_dealer_preferred")
