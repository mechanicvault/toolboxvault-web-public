"""Support ticket schemas: the exact-key payloads.

User face: a ticket summary (list rows) and a ticket detail (the
ticket + its messages). The operator face adds the owner's
identity (name / email / account number) so the support desk can
tell whose ticket it is — those fields exist ONLY on the admin
shapes.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class TicketCreate(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=10000)


class MessageWrite(BaseModel):
    body: str = Field(min_length=1, max_length=10000)


class StatusWrite(BaseModel):
    status: str = Field(pattern="^(open|under_review|closed)$")


class SupportStats(BaseModel):
    open_tickets_count: int


class MessagePublic(BaseModel):
    id: uuid.UUID
    author_kind: str
    body: str
    created_at: datetime


class TicketSummary(BaseModel):
    id: uuid.UUID
    subject: str
    status: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0
    last_message_preview: str = ""
    # "user" | "operator" | "" (no messages): whose message is
    # newest — the help page's status strip reads it.
    last_message_author_kind: str = ""
    # Row 386: an update landed after the owner last opened
    # the ticket — the member list badges the subject NEW.
    has_unviewed_update: bool = False


class TicketDetail(TicketSummary):
    messages: list[MessagePublic] = []


class AdminTicketSummary(TicketSummary):
    # user_id is None for a GUEST ticket (row 384): the identity
    # then rides in user_name / user_email (the guest's), and
    # is_guest says what the desk is looking at.
    user_id: uuid.UUID | None
    user_name: str = ""
    user_email: str = ""
    user_account_number: str = ""
    is_guest: bool = False


class AdminTicketDetail(TicketDetail):
    user_id: uuid.UUID | None
    user_name: str = ""
    user_email: str = ""
    user_account_number: str = ""
    is_guest: bool = False


# -- public contact form (row 384) -----------------


class ContactGateView(BaseModel):
    """The contact door's public posture: the Turnstile site key
    (empty when the check is not armed). The form cookie rides
    the response headers, not the body."""

    turnstile_site_key: str = ""


class ContactWrite(BaseModel):
    """One public contact submission. `website` is the honeypot
    (always empty from a person); `turnstile_token` carries the
    browser's bot-check answer while the check is armed."""

    name: str = Field(min_length=1, max_length=200)
    email: EmailStr = Field(max_length=320)
    subject: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=10000)
    website: str = Field(default="", max_length=200)
    turnstile_token: str = Field(default="", max_length=2048)
    locale: str = Field(default="en", pattern="^(en|es)$")


class ContactConfirm(BaseModel):
    token: str = Field(min_length=1, max_length=200)


class ContactAnswer(BaseModel):
    """The contact door's only answers: a submission was taken
    (and a confirmation mailed — or silently not, when a screen
    refused it; the answer never says which), or a confirmation
    completed."""

    status: str


# -- how-to videos -----------------


class HelpVideoPublic(BaseModel):
    """The member face: published videos only."""

    id: uuid.UUID
    title: str
    summary: str = ""
    youtube_id: str
    section: str
    category: str = "general"
    sort_order: int = 0


class AdminHelpVideo(HelpVideoPublic):
    is_published: bool = False
    created_at: datetime
    updated_at: datetime


class HelpVideoWrite(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(default="", max_length=1000)
    # A YouTube watch/short/embed URL or the bare video id —
    # the service normalizes it to the id and validates it.
    youtube: str = Field(min_length=1, max_length=500)
    section: str = Field(pattern="^(website|app)$")
    # One of models.VIDEO_CATEGORIES (validated in the service);
    # defaulted so older operator clients keep working.
    category: str = Field(default="general", max_length=32)
    sort_order: int = 0
    is_published: bool = False
