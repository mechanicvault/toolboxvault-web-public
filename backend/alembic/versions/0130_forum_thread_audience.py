"""Sheet row 439: forum threads gain an audience.

Ryan's order (2026-11-29, on audit finding #5): the forums are
public to read, and when a moderator makes a thread they choose
its audience — public, member only, or moderator and above only.
The choice lives on the thread: forum_threads.audience, one of
'public' | 'members' | 'moderators', defaulting to 'public' so
every existing thread stays exactly as readable as it is today.

Verified against the live production schema before shipping
(2026-11-29): forum_threads carries id / category_id /
author_id / title / pinned / locked / held / author_gone /
last_post_at / last_post_id / created_at / updated_at — no
audience column yet, no other pending change to the table.

Revision ID: 0130_forum_thread_audience
Revises: 0129_drop_roadmap_entries
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0130_forum_thread_audience"
down_revision = "0129_drop_roadmap_entries"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "forum_threads",
        sa.Column(
            "audience",
            sa.String(length=20),
            nullable=False,
            server_default="public",
        ),
    )


def downgrade() -> None:
    op.drop_column("forum_threads", "audience")
