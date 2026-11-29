"""Guest contact tickets (sheet row 384, Ryan 2026-11-25).

Ryan's ask: an unregistered user needs a way to contact him —
a public contact form with firm spam blocking. Confirmed
submissions land in the Support desk as GUEST tickets, so:

- support_tickets.user_id becomes nullable and gains
  guest_name / guest_email: a guest ticket's owner identity
  rides on the ticket itself (no account exists).
- support_messages.author_id becomes nullable: the guest's
  opening message has no account to point at (its
  author_kind still reads "user" — the visitor's side of the
  thread).
- guest_contact_submissions holds a submission between the
  form and the sender's email-confirmation click: the ticket
  is created ONLY when the sender proves the address is
  theirs by clicking the link mailed to it. Only the token's
  SHA-256 hash is stored (the opaque-token rule).

Verified against the live schema before writing (2026-11-25):
support_tickets.user_id uuid NOT NULL FK->users CASCADE,
support_messages.author_id uuid NOT NULL FK->users CASCADE,
alembic head 0123_free_tier_50.

Revision ID: 0124_guest_contact_tickets
Revises: 0123_free_tier_50
Create Date: 2026-11-25
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0124_guest_contact_tickets"
down_revision = "0123_free_tier_50"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("support_tickets", "user_id", nullable=True)
    op.add_column(
        "support_tickets",
        sa.Column("guest_name", sa.String(200), nullable=True),
    )
    op.add_column(
        "support_tickets",
        sa.Column("guest_email", sa.String(320), nullable=True),
    )
    op.add_column(
        "support_tickets",
        sa.Column("guest_locale", sa.String(2), nullable=True),
    )
    op.alter_column("support_messages", "author_id", nullable=True)
    op.create_table(
        "guest_contact_submissions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("locale", sa.String(2), nullable=False, server_default="en"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "ticket_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("support_tickets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.UniqueConstraint("token_hash", name="uq_guest_contact_token_hash"),
    )


def downgrade() -> None:
    op.drop_table("guest_contact_submissions")
    # Guest-authored rows cannot survive the NOT NULL restore;
    # they exist only because of this migration.
    op.execute("DELETE FROM support_messages WHERE author_id IS NULL")
    op.execute("DELETE FROM support_tickets WHERE user_id IS NULL")
    op.alter_column("support_messages", "author_id", nullable=False)
    op.drop_column("support_tickets", "guest_locale")
    op.drop_column("support_tickets", "guest_email")
    op.drop_column("support_tickets", "guest_name")
    op.alter_column("support_tickets", "user_id", nullable=False)
