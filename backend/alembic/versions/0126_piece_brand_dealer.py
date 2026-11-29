"""Set pieces carry their own brand + dealer tag (sheet row 394, Ryan 2026-11-26).

Ryan's ask: when a user adds an addon item to a set, they
should be able to choose a dealer and a brand for that addon
item — they might not always match the set's own dealer and
brand. Set pieces had neither field: a piece was name / part
number / serial / price / date only, so an addon bought from
a different dealer under a different brand had nowhere to
record it.

- set_pieces.brand: varchar(200) NOT NULL DEFAULT '' — the
  same shape as tools.brand / batteries.brand.
- set_pieces.dealer_company_id: uuid NULL, FK to
  dealer_companies.id ON DELETE SET NULL — the same dealer
  tag contract as tools.dealer_company_id (migration 0016):
  a bare reference, validated against the caller's visible
  companies at write time, hidden on payloads when the
  dealers module is off for the caller.

The column lands plain and the foreign key is created
through batch mode — the 0016 pattern: SQLite (the
migration-test dialect) cannot ALTER a foreign key into an
existing table; Postgres renders the same operations as
plain ALTERs.

Verified against the live schema before writing
(2026-11-26): set_pieces has id / set_id / owner_id / kind /
name / part_number / serial_number / status / price /
purchase_date / sort_order / attachments / created_at /
updated_at / repair_state / repair_problem — no brand, no
dealer column; alembic head 0125_unviewed_update_badges.

Revision ID: 0126_piece_brand_dealer
Revises: 0125_unviewed_update_badges
Create Date: 2026-11-26
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0126_piece_brand_dealer"
down_revision = "0125_unviewed_update_badges"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "set_pieces",
        sa.Column(
            "brand", sa.String(length=200), nullable=False, server_default=""
        ),
    )
    op.add_column(
        "set_pieces",
        sa.Column(
            "dealer_company_id", postgresql.UUID(as_uuid=True), nullable=True
        ),
    )
    with op.batch_alter_table("set_pieces") as batch_op:
        batch_op.create_foreign_key(
            "fk_set_pieces_dealer_company_id",
            "dealer_companies",
            ["dealer_company_id"],
            ["id"],
            ondelete="SET NULL",
        )
    op.create_index(
        "ix_set_pieces_dealer_company_id",
        "set_pieces",
        ["dealer_company_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_set_pieces_dealer_company_id", table_name="set_pieces"
    )
    with op.batch_alter_table("set_pieces") as batch_op:
        batch_op.drop_constraint(
            "fk_set_pieces_dealer_company_id", type_="foreignkey"
        )
    op.drop_column("set_pieces", "dealer_company_id")
    op.drop_column("set_pieces", "brand")
