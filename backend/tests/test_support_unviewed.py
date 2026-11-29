"""Support tickets — the NEW badge for unviewed updates (row 386).

Pins: a fresh ticket carries no badge for its owner; a team
reply badges it; a team status change badges it; opening the
ticket clears it; the owner's own reply and close never badge
it; the desk reading the ticket does NOT clear the owner's
badge (only the owner's own open stamps the view).
"""

import uuid

import pytest

from app.modules.core import models as core_models
from tests.conftest import auth_headers

MECHANIC = "mechanic_technician"


def _make_user(db, account_number: str, email: str, name: str, *, operator=False):
    user = core_models.User(
        id=uuid.uuid4(),
        account_number=account_number,
        email=email,
        name=name,
        password_hash="not-a-real-hash",
        account_types=[MECHANIC],
        is_operator=operator,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture()
def member(db):
    return _make_user(db, "TV-M-000501", "badge-owner@example.com", "Bea Badge")


@pytest.fixture()
def operator(db):
    return _make_user(
        db, "TV-M-000509", "badge-desk@example.com", "Dee Desk", operator=True
    )


def _create(client, user, subject="App logs me out"):
    resp = client.post(
        "/api/support/tickets",
        json={"subject": subject, "body": "Every few minutes, gone."},
        headers=auth_headers(user),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _mine(client, user):
    resp = client.get("/api/support/tickets", headers=auth_headers(user))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _flag(client, user, ticket_id):
    rows = [t for t in _mine(client, user) if t["id"] == ticket_id]
    assert len(rows) == 1
    return rows[0]["has_unviewed_update"]


def _team_reply(client, operator, ticket_id, body="We are looking into it."):
    resp = client.post(
        f"/api/admin/support/tickets/{ticket_id}/messages",
        json={"body": body},
        headers=auth_headers(operator),
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


def test_fresh_ticket_has_no_badge(client, member):
    created = _create(client, member)
    assert created["has_unviewed_update"] is False
    assert _flag(client, member, created["id"]) is False


def test_team_reply_badges_until_owner_opens(client, member, operator):
    created = _create(client, member)
    _team_reply(client, operator, created["id"])
    assert _flag(client, member, created["id"]) is True
    # The desk reading it does not clear the owner's badge.
    resp = client.get(
        f"/api/admin/support/tickets/{created['id']}",
        headers=auth_headers(operator),
    )
    assert resp.status_code == 200, resp.text
    assert _flag(client, member, created["id"]) is True
    # The owner opening it clears the badge — in the very
    # response that renders the thread.
    detail = client.get(
        f"/api/support/tickets/{created['id']}", headers=auth_headers(member)
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["has_unviewed_update"] is False
    assert _flag(client, member, created["id"]) is False


def test_team_status_change_badges(client, member, operator):
    created = _create(client, member)
    resp = client.post(
        f"/api/admin/support/tickets/{created['id']}/status",
        json={"status": "closed"},
        headers=auth_headers(operator),
    )
    assert resp.status_code == 200, resp.text
    assert _flag(client, member, created["id"]) is True


def test_owner_reply_and_close_never_badge(client, member, operator):
    created = _create(client, member)
    _team_reply(client, operator, created["id"])
    assert _flag(client, member, created["id"]) is True
    resp = client.post(
        f"/api/support/tickets/{created['id']}/messages",
        json={"body": "Thanks — here is more detail."},
        headers=auth_headers(member),
    )
    assert resp.status_code in (200, 201), resp.text
    assert _flag(client, member, created["id"]) is False
    _team_reply(client, operator, created["id"], body="One more note.")
    assert _flag(client, member, created["id"]) is True
    closed = client.post(
        f"/api/support/tickets/{created['id']}/close",
        headers=auth_headers(member),
    )
    assert closed.status_code == 200, closed.text
    assert _flag(client, member, created["id"]) is False
