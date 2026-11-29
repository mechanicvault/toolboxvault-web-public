"""Sheet row 384: the public contact door.

A visitor with no account messages the support desk through
layers, each proven here:

- submit parks a PENDING submission and mails a confirmation
  link — nothing reaches the desk yet;
- only the confirmation click creates the guest ticket (owner
  identity on the ticket, no account) and notifies operators;
- links and firewall-held content are refused SILENTLY (the
  answer never varies, no pending row, no email);
- the honeypot and the fill-time stamp drop bots the same
  silent way; per-IP and per-email budgets throttle floods;
- an operator reply to a guest ticket goes out by EMAIL (the
  guest has no inbox), and a status change doesn't crash on
  the missing inbox.
"""

import uuid
from datetime import datetime, timedelta, timezone

import jwt

from app.core.config import settings
from app.modules.core import models as core_models
from app.modules.messaging import spam as spam_firewall
from app.modules.support import models as support_models
from tests.conftest import auth_headers

MECHANIC = "mechanic_technician"


def _operator(db):
    user = core_models.User(
        id=uuid.uuid4(),
        account_number="TV-M-000309",
        email="desk@example.com",
        name="Dee Desk",
        password_hash="not-a-real-hash",
        account_types=[MECHANIC],
        is_operator=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _submit(client, n=1, **extra):
    body = {
        "name": "Gail Guest",
        "email": f"guest{n}@example.com",
        "subject": "Locked out of my account",
        "message": "The sign-in page keeps refusing my password.",
    }
    body.update(extra)
    return client.post("/api/support/contact", json=body)


def _pending(db):
    return db.query(support_models.GuestContactSubmission).all()


def _outbox(db, kind=None):
    q = db.query(core_models.EmailOutbox)
    if kind:
        q = q.filter(core_models.EmailOutbox.kind == kind)
    return q.all()


def _token_from_outbox(db):
    rows = _outbox(db, "contact_confirm")
    assert rows, "no confirmation email was recorded"
    marker = "/contact/confirm?token="
    body = rows[-1].body
    assert marker in body, body
    return body.split(marker, 1)[1].split()[0]


def test_gate_stamps_the_contact_form_cookie(client):
    response = client.get("/api/support/contact-gate")
    assert response.status_code == 200
    assert response.json()["turnstile_site_key"] == ""
    assert "tv-contact-form=" in response.headers.get("set-cookie", "")


def test_submit_parks_pending_and_mails_confirmation(client, db):
    _operator(db)
    assert _submit(client).status_code == 202
    rows = _pending(db)
    assert len(rows) == 1
    assert rows[0].confirmed_at is None
    assert rows[0].ticket_id is None
    # Nothing in the desk yet.
    assert db.query(support_models.SupportTicket).count() == 0
    assert len(_outbox(db, "contact_confirm")) == 1


def test_confirmation_creates_the_guest_ticket(client, db):
    operator = _operator(db)
    _submit(client)
    token = _token_from_outbox(db)
    response = client.post(
        "/api/support/contact/confirm", json={"token": token}
    )
    assert response.status_code == 200
    ticket = db.query(support_models.SupportTicket).one()
    assert ticket.user_id is None
    assert ticket.guest_name == "Gail Guest"
    assert ticket.guest_email == "guest1@example.com"
    assert ticket.subject == "Locked out of my account"
    opener = db.query(support_models.SupportMessage).one()
    assert opener.author_id is None
    assert opener.author_kind == "user"
    # The desk sees it, flagged as a guest with the identity.
    listing = client.get(
        "/api/admin/support/tickets", headers=auth_headers(operator)
    ).json()
    assert listing[0]["is_guest"] is True
    assert listing[0]["user_id"] is None
    assert listing[0]["user_email"] == "guest1@example.com"
    # And every operator's inbox heard about it.
    inbox = client.get(
        "/api/core/notifications", headers=auth_headers(operator)
    ).json()
    assert any(n["kind"] == "support_ticket_new" for n in inbox)
    # A second click on the same link is refused.
    assert (
        client.post(
            "/api/support/contact/confirm", json={"token": token}
        ).status_code
        == 400
    )


def test_unknown_and_expired_tokens_are_refused(client, db):
    assert (
        client.post(
            "/api/support/contact/confirm", json={"token": "nope"}
        ).status_code
        == 400
    )
    _submit(client)
    row = _pending(db)[0]
    row.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db.commit()
    token = _token_from_outbox(db)
    assert (
        client.post(
            "/api/support/contact/confirm", json={"token": token}
        ).status_code
        == 400
    )
    assert db.query(support_models.SupportTicket).count() == 0


def test_a_link_in_the_message_is_silently_refused(client, db):
    response = _submit(
        client, message="See my site at https://example.com please"
    )
    assert response.status_code == 202  # the answer never varies
    assert _pending(db) == []
    assert _outbox(db, "contact_confirm") == []


def test_firewall_held_content_is_silently_refused(client, db, monkeypatch):
    monkeypatch.setattr(
        spam_firewall, "screen_body", lambda *a, **k: ("held", ["lure"])
    )
    assert _submit(client).status_code == 202
    assert _pending(db) == []


def test_honeypot_and_fresh_stamp_drop_silently(client, db):
    assert _submit(client, website="http://spam.example").status_code == 202
    assert _pending(db) == []
    client.get("/api/support/contact-gate")  # fresh stamp
    assert _submit(client, n=2).status_code == 202
    assert _pending(db) == []
    # An aged stamp (a person who took time to write) goes through.
    now = datetime.now(timezone.utc)
    client.cookies.set(
        "tv-contact-form",
        jwt.encode(
            {
                "purpose": "contact_form",
                "iat": now - timedelta(seconds=30),
                "exp": now + timedelta(hours=1),
            },
            settings.jwt_secret,
            algorithm=settings.jwt_algorithm,
        ),
    )
    assert _submit(client, n=3).status_code == 202
    assert len(_pending(db)) == 1


def test_per_email_budget_throttles(client, db):
    for n in range(3):
        assert (
            _submit(client, n=7, subject=f"Question {n}").status_code == 202
        )
    # Same claimed address, fourth in the hour: throttled.
    assert _submit(client, n=7, subject="Question 4").status_code == 429


def test_operator_reply_to_a_guest_goes_out_by_email(client, db):
    operator = _operator(db)
    _submit(client)
    token = _token_from_outbox(db)
    client.post("/api/support/contact/confirm", json={"token": token})
    ticket = db.query(support_models.SupportTicket).one()
    reply = client.post(
        f"/api/admin/support/tickets/{ticket.id}/messages",
        json={"body": "Use the reset link on the sign-in page."},
        headers=auth_headers(operator),
    )
    assert reply.status_code == 200, reply.text
    sent = _outbox(db, "support_guest_reply")
    assert len(sent) == 1
    assert sent[0].recipient == "guest1@example.com"
    assert "reset link" in sent[0].body
    # A status change on a guest ticket works too (no inbox to
    # notify, no crash).
    closed = client.post(
        f"/api/admin/support/tickets/{ticket.id}/status",
        json={"status": "closed"},
        headers=auth_headers(operator),
    )
    assert closed.status_code == 200, closed.text
