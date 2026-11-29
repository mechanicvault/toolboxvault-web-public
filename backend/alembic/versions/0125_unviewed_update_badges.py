"""Unviewed-update NEW badges (sheet row 386, Ryan 2026-11-25).

Ryan's ask: in the feedback, support ticket, and bug report
lists, a row whose latest update the user has not viewed
carries a small NEW badge after its name. Two pieces of state
make that honest:

- support_tickets.owner_viewed_at: when the ticket's owner
  last opened the ticket. A ticket has exactly one owner, so
  the stamp rides the ticket; the list compares it against
  updated_at (which only the team's replies and status
  changes advance past the owner's own actions, because the
  owner's every write re-stamps their view in the same
  commit). NULL = the owner has not opened it since before
  this column existed; the service then reads the ticket's
  creation as the baseline.
- feedback_post_views: one row per (post, user) holding when
  that user last opened the post — a board post has many
  readers, so the stamp cannot ride the post. Mirrors
  feedback_votes' shape: post_id is a CASCADE foreign key,
  user_id is a plain indexed column.

The feedback service also starts advancing
feedback_posts.updated_at on comments and status/urgency
changes (it never moved after creation before this row);
that timestamp is the activity clock the badge reads.

Verified against the live schema before writing (2026-11-25):
support_tickets.user_id uuid NULL FK->users CASCADE,
created_at/updated_at timestamptz NOT NULL, feedback_posts
present with timestamptz created_at/updated_at NOT NULL,
alembic head 0124_guest_contact_tickets.

Revision ID: 0125_unviewed_update_badges
Revises: 0124_guest_contact_tickets
Create Date: 2026-11-25
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0125_unviewed_update_badges"
down_revision = "0124_guest_contact_tickets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "support_tickets",
        sa.Column("owner_viewed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "feedback_post_views",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
        ),
        sa.Column(
            "post_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("feedback_posts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "viewed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("post_id", "user_id", name="uq_feedback_view_post_user"),
    )
    op.create_index(
        "ix_feedback_post_views_post_id", "feedback_post_views", ["post_id"]
    )
    op.create_index(
        "ix_feedback_post_views_user_id", "feedback_post_views", ["user_id"]
    )


def downgrade() -> None:
    op.drop_table("feedback_post_views")
    op.drop_column("support_tickets", "owner_viewed_at")
