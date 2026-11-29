"""Support ticket tables.

The Help & Support page's ticket system: a signed-in member opens
a ticket, trades messages with the support team (operators), and
the ticket moves through a small lifecycle:

  - open — waiting on the team (a fresh ticket, or the
                  member replied while it was under review).
  - under_review — the team has it in hand (an operator reply
                  lands a ticket here automatically).
  - closed — done; no more replies from the member side.

(Owner steer 2026-10-24: exactly these three statuses. The
shipped "answered" became "under_review" — migration 0053
rewrites existing rows.)

Two tables:

- support_tickets — one conversation thread: owner (user_id, a
  real FK with CASCADE — a ticket is private two-party mail, not
  public content, so it dies with the account), subject, status.
- support_messages — the messages inside a ticket, oldest first.
  author_id is a real FK too (CASCADE); author_kind records which
  side of the desk wrote it ("user" | "operator") so the thread
  renders correctly without joining anything.

- help_videos — the How-to videos tab's list: operator-managed entries,
  each a title, one line about what it teaches, the YouTube
  video id (videos live on the Toolbox Vault YouTube channel
  and play in place — no video files are hosted here), the
  side it belongs to ("website" | "app"), a display order and
  a published flag. Unpublished rows are operator drafts; the
  member face only ever sees published ones. No owner: like
  forum categories, these are platform furniture.
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

STATUSES = ("open", "under_review", "closed")
AUTHOR_KINDS = ("user", "operator")
VIDEO_SECTIONS = ("website", "app")

# The category catalog: every video carries
# one category — the site area it teaches — and the How-to
# Videos page tabs its list by these, ALL first. Keys are
# stored; the labels live in the frontend dictionaries
# (videos.cat.*). "general" is the default: every video that
# existed before the category landed wears it.
VIDEO_CATEGORIES = (
    "general",
    "inventory",
    "records",
    "dealers",
    "claims",
    "truck-accounts",
    "borrowing",
    "reports",
    "downloads",
    "settings",
)


def _utcnow() -> datetime:
    """Python-side clock (the feedback rule): message order must
    be insertion-true even inside one database-clock tick."""
    return datetime.now(timezone.utc)


class SupportTicket(Base):
    __tablename__ = "support_tickets"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # Nullable since row 384 (migration 0124): a GUEST ticket —
    # one born from the public contact form — has no account;
    # its owner identity rides in the guest_* fields instead.
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    guest_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    guest_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    guest_locale: Mapped[str | None] = mapped_column(String(2), nullable=True)
    # When the owner last opened this ticket (row 386,
    # migration 0125): the member list's NEW badge compares it
    # against updated_at. NULL = not opened since the column
    # existed; the service reads creation as the baseline then.
    owner_viewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    # open | under_review | closed (STATUSES)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="open", index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, server_default=func.now()
    )


class SupportMessage(Base):
    __tablename__ = "support_messages"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    ticket_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("support_tickets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Nullable since row 384: a guest ticket's opening message
    # has no account to point at (author_kind still reads the
    # visitor's side of the thread).
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
    )
    # user | operator (AUTHOR_KINDS)
    author_kind: Mapped[str] = mapped_column(String(10), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, server_default=func.now()
    )


class HelpVideo(Base):
    __tablename__ = "help_videos"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    # One line about what the walkthrough teaches.
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # The YouTube video id only (the service extracts it from
    # whatever the operator pastes — a watch URL, a short link,
    # or the bare id — and validates the shape).
    youtube_id: Mapped[str] = mapped_column(String(32), nullable=False)
    # website | app (VIDEO_SECTIONS)
    section: Mapped[str] = mapped_column(
        String(10), nullable=False, default="website", index=True
    )
    # One of VIDEO_CATEGORIES — the site area the video teaches;
    # the How-to Videos page's category tabs read it.
    category: Mapped[str] = mapped_column(
        String(32), nullable=False, default="general", index=True
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Drafts (False) are operator-only; the member face lists
    # published rows only.
    is_published: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, server_default=func.now()
    )


class GuestContactSubmission(Base):
    """A public contact-form submission awaiting its sender's
    email confirmation (row 384, migration 0124).

    The form never delivers directly: a submission lands here,
    a confirmation link is mailed to the address it claims, and
    only the click on that link creates the guest ticket (and
    stamps confirmed_at + ticket_id). Only the token's SHA-256
    hash is stored — the plain token travels in the email alone
    (the opaque-token rule). Unconfirmed rows are inert: nothing
    in the desk ever reads them.
    """

    __tablename__ = "guest_contact_submissions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    token_hash: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True
    )
    locale: Mapped[str] = mapped_column(String(2), nullable=False, default="en")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ticket_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("support_tickets.id", ondelete="SET NULL"),
        nullable=True,
    )
