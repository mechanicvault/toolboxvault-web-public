"""Claims carry no number (sheet row 414, Ryan 2026-11-26).

Ryan's order: "Just remove all aspects of a claim number.
No lists should have the claim number, the claim should
not have a claim number, nothing, no need for it. All
claims are just listed by the item name the user is
claiming."

The minted reference (CL-<year>-<seq> for warranty claims,
DC-<year>-<seq> for disaster claims) is removed outright:

- claims.claim_number / claim_year / number_seq dropped.
- The uniqueness backstop uq_claims_owner_year_kind_seq
  (migration 0024, kind added by 0076) dropped with them —
  there is no sequence left to keep unique.

The application stops minting, storing, returning and
rendering the number in the same change: claim views,
search, exports, the claim package PDF, dealer rosters,
the maintenance board and every guard/notification string
that quoted it. A claim is identified by the item it
covers (the summary's first_item_name), as Ryan directed.

Verified against the live schema before writing
(2026-11-26): claims carries claim_number varchar(20)
NOT NULL DEFAULT '', claim_year integer NOT NULL
DEFAULT 0, number_seq integer NOT NULL DEFAULT 0, and
the unique constraint uq_claims_owner_year_kind_seq on
(owner_id, claim_year, kind, number_seq). Production
alembic head before this migration: 0126.

Downgrade note: it restores the columns (empty numbers)
and the constraint, but the historical numbers themselves
are gone — they were display references, never keys, and
nothing joins on them.

Revision ID: 0127_claims_no_number
Revises: 0126_piece_brand_dealer
Create Date: 2026-11-26
"""

from alembic import op
import sqlalchemy as sa

revision = "0127_claims_no_number"
down_revision = "0126_piece_brand_dealer"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("claims") as batch:
        batch.drop_constraint("uq_claims_owner_year_kind_seq", type_="unique")
        batch.drop_column("number_seq")
        batch.drop_column("claim_year")
        batch.drop_column("claim_number")


def downgrade() -> None:
    with op.batch_alter_table("claims") as batch:
        batch.add_column(
            sa.Column(
                "claim_number",
                sa.String(length=20),
                nullable=False,
                server_default="",
            )
        )
        batch.add_column(
            sa.Column(
                "claim_year",
                sa.Integer(),
                nullable=False,
                server_default="0",
            )
        )
        batch.add_column(
            sa.Column(
                "number_seq",
                sa.Integer(),
                nullable=False,
                server_default="0",
            )
        )
        batch.create_unique_constraint(
            "uq_claims_owner_year_kind_seq",
            ["owner_id", "claim_year", "kind", "number_seq"],
        )
