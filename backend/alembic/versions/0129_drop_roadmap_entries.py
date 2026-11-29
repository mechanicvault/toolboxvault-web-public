"""Sheet row 441: the Roadmap feature is removed end to end.

Ryan's order (2026-11-29, revising audit finding #8): the public
"What's coming" roadmap page goes — the forums and the system's
direct communication cover that job. The code (public page, admin
surface, endpoints, model) is removed in the same change; this
migration removes the stored items with the table itself.

Verified against the live production schema before shipping
(2026-11-29): roadmap_entries is a standalone table — id uuid
PK, title varchar(200) NOT NULL, note text NOT NULL default '',
stage varchar(20) NOT NULL default 'idea', sort_order integer
NOT NULL default 0, created_at / updated_at timestamptz NOT NULL
default now() — no foreign keys in or out, and exactly 1 row
(the leftover "Test road map" post the audit found).

The downgrade recreates the table EMPTY, in its exact live
shape: a feature removal's rows do not come back.

Revision ID: 0129_drop_roadmap_entries
Revises: 0128_users_tbv_account_numbers
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0129_drop_roadmap_entries"
down_revision = "0128_users_tbv_account_numbers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("roadmap_entries")


def downgrade() -> None:
    op.create_table(
        "roadmap_entries",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), primary_key=True
        ),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column(
            "note", sa.Text(), nullable=False, server_default=""
        ),
        sa.Column(
            "stage",
            sa.String(length=20),
            nullable=False,
            server_default="idea",
        ),
        sa.Column(
            "sort_order", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
