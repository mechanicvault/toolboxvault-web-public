"""The public contact door (sheet row 384).

An unregistered visitor's way to reach the support desk, built
so spam has to work for every inch of it:

- The form itself is trapped (honeypot + fill-time stamp +
  Turnstile while armed) and budgeted (per-IP and per-email
  rate limits) in the routes, before anything lands here.
- A submission lands in `guest_contact_submissions` as PENDING
  and a confirmation link is mailed to the address it claims.
  Nothing reaches the desk yet.
- Only the click on that link — proof the sender owns the
  address — creates the guest ticket (service.create_guest_ticket)
  and notifies the operators.

Screens applied here, before the pending row exists: any
external link in an anonymous submission refuses it outright
(the door takes words, not links), and the messaging spam
firewall's content screen (blocked domains / lure patterns)
holds what it catches. A refused screen is SILENT: the door's
answer never varies, so a sender can't probe which screen
fired — their confirmation email simply never arrives, the
same outward shape as a typo'd address.
"""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import notifications
from app.core.security import generate_opaque_token, hash_opaque_token
from app.modules.messaging import spam as spam_firewall
from app.modules.support import models, service

CONFIRM_TTL_HOURS = 48

# screen_body's blast check engages only with a recipient; a
# guest has none, so the content screen runs on domains and
# lure patterns alone (the link rule above is stricter still).
_GUEST_SCREEN_ID = uuid.UUID(int=0)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime) -> datetime:
    """Stored timestamps can come back offset-naive (SQLite);
    the house reading is UTC (see billing/entitlements._aware)."""
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def submit(
    db: Session,
    *,
    name: str,
    email: str,
    subject: str,
    message: str,
    locale: str,
) -> None:
    """Screen one submission; on a pass, park it as pending and
    mail the confirmation link. A screen refusal returns
    silently — no row, no email, no signal."""
    text = f"{subject}\n{message}"
    if spam_firewall.extract_domains(text):
        return  # no external links in anonymous submissions
    status, _flags = spam_firewall.screen_body(db, _GUEST_SCREEN_ID, text)
    if status == "held":
        return
    plain, hashed = generate_opaque_token()
    db.add(
        models.GuestContactSubmission(
            name=name[:200],
            email=email[:320],
            subject=subject[:200],
            message=message,
            token_hash=hashed,
            locale=locale or "en",
            expires_at=_now() + timedelta(hours=CONFIRM_TTL_HOURS),
        )
    )
    db.commit()
    notifications.send_contact_confirmation_email(
        db, email=email, name=name, plain_token=plain, locale=locale or "en"
    )


def confirm(db: Session, plain_token: str) -> bool:
    """Trade a confirmation token for a guest ticket. True only
    for a live, unused, unexpired token; every other answer is
    the same False (no oracle about which)."""
    row = db.scalar(
        select(models.GuestContactSubmission).where(
            models.GuestContactSubmission.token_hash
            == hash_opaque_token(plain_token)
        )
    )
    if row is None or row.confirmed_at is not None:
        return False
    if _aware(row.expires_at) < _now():
        return False
    ticket = service.create_guest_ticket(
        db,
        name=row.name,
        email=row.email,
        locale=row.locale,
        subject=row.subject,
        body=row.message,
    )
    row.confirmed_at = _now()
    row.ticket_id = ticket["id"]
    db.commit()
    return True
