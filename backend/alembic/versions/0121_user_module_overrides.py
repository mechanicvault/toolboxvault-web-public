"""Per-user admin module overrides (sheet row 347, Ryan 2026-11-24).

Ryan's words: "the admin can grant user access to things
their tier level normally wouldn't give them. That is the
whole point of this area. Or in reverse to take something
away from the users if the admin chooses to."

Adds user_module_overrides: one operator verdict per
(user, module) — "grant" gives a module the account's
groups/tier deny, "revoke" takes one they would otherwise
have. No row = the account's own layers decide.

Revision ID: 0121_user_module_overrides
Revises: 0120_catalog_admission
Create Date: 2026-11-24
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0121_user_module_overrides"
down_revision = "0120_catalog_admission"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_module_overrides",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("module_id", sa.String(64), nullable=False),
        sa.Column("mode", sa.String(8), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "user_id", "module_id", name="uq_user_module_override"
        ),
    )
    op.create_index(
        "ix_user_module_overrides_user_id",
        "user_module_overrides",
        ["user_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_user_module_overrides_user_id",
        table_name="user_module_overrides",
    )
    op.drop_table("user_module_overrides")
