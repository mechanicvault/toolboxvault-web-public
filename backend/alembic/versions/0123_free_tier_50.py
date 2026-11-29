"""Free tier is 50 items (sheet row 370, Ryan 2026-11-25).

Ryan's words: "The entire site is going to change to 50
items for the free tier, not 20. A set is only considered
1 item, So if a set has 13 pieces to the set, the user can
input all 13 pieces as the set pieces, but the count only
goes up to 1 for the how many items the user has for their
50 items free tier."

The counting rule Ryan names is already the system's rule
(billing.entitlements.asset_count: a set is one tool record,
tools attached into a set do not count while attached, set
pieces are not assets). This migration changes the one
enforced number: the free plan's catalog item_limit, 20 -> 50.
Every stated number follows from this row (the landing
config reads the catalog) or was updated in the same commit
(fallback default, client fallback, copy, Terms).

Revision ID: 0123_free_tier_50
Revises: 0122_feedback_post_photo
Create Date: 2026-11-25
"""

from alembic import op

revision = "0123_free_tier_50"
down_revision = "0122_feedback_post_photo"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE plans SET item_limit = 50 WHERE plan_key = 'free'"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE plans SET item_limit = 20 WHERE plan_key = 'free'"
    )
