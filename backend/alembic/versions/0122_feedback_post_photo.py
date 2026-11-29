"""Feedback post photo (sheet row 364, Ryan 2026-11-25).

Ryan's words: "report a bug should allow to use to attach
a photo as well to help show what the problem is."

Adds feedback_posts.photo_key: the object-storage key of
the ONE photo a filer may attach to their post (bytes live
in storage; only the key is stored, the platform's standing
rule). Nullable — every existing post has no photo.

Revision ID: 0122_feedback_post_photo
Revises: 0121_user_module_overrides
Create Date: 2026-11-25
"""

import sqlalchemy as sa
from alembic import op

revision = "0122_feedback_post_photo"
down_revision = "0121_user_module_overrides"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "feedback_posts",
        sa.Column("photo_key", sa.String(500), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("feedback_posts", "photo_key")
