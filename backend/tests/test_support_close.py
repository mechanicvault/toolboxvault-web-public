"""Support tickets — the owner closes their own ticket (row 385).

Pins: the close lever exists on the member face
(POST /api/support/tickets/{id}/close); it is owner-scoped (a
foreign id is the member face's standing 404, anonymous is
401); closing sets status closed, which the desk sees too; the
operators hear about it once (`support_ticket_closed`); a
second close is a silent no-op; a closed ticket refuses member
replies (the standing rule, exercised through the new path).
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
    return _make_user(db, "TV-M-000401", "closer@example.com", "Casey Closer")


@pytest.fixture()
def other(db):
    return _make_user(db, "TV-M-000402", "outsider@example.com", "Ollie Outsider")


@pytest.fixture()
def operator(db):
    return _make_user(db, "TV-M-000409", "desk2@example.com", "Dee Desk", operator=True)


def _create(client, user, subject="App logs me out"):
    resp = client.post(
        "/api/support/tickets",
        json={"subject": subject, "body": "Every few minutes, gone."},
        headers=auth_headers(user),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _inbox(client, user) -> list[dict]:
    resp = client.get("/api/core/notifications", headers=auth_headers(user))
    assert resp.status_code == 200
    return resp.json()


def test_owner_closes_and_the_desk_sees_it(client, member, operator):
    created = _create(client, member)
    resp = client.post(
        f"/api/support/tickets/{created['id']}/close",
        headers=auth_headers(member),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "closed"

    mine = client.get("/api/support/tickets", headers=auth_headers(member))
    assert mine.json()[0]["status"] == "closed"

    desk = client.get(
        "/api/admin/support/tickets", headers=auth_headers(operator)
    )
    assert desk.status_code == 200
    rows = [r for r in desk.json() if r["id"] == created["id"]]
    assert len(rows) == 1 and rows[0]["status"] == "closed"

    notes = [
        n for n in _inbox(client, operator)
        if n["kind"] == "support_ticket_closed"
    ]
    assert len(notes) == 1
    assert notes[0]["data"]["ticket_id"] == created["id"]


def test_close_is_owner_scoped(client, member, other):
    created = _create(client, member)
    resp = client.post(
        f"/api/support/tickets/{created['id']}/close",
        headers=auth_headers(other),
    )
    assert resp.status_code == 404
    detail = client.get(
        f"/api/support/tickets/{created['id']}", headers=auth_headers(member)
    )
    assert detail.json()["status"] == "open"


def test_close_needs_a_signed_in_owner(client, member):
    created = _create(client, member)
    resp = client.post(f"/api/support/tickets/{created['id']}/close")
    assert resp.status_code == 401


def test_second_close_is_a_silent_no_op(client, member, operator):
    created = _create(client, member)
    first = client.post(
        f"/api/support/tickets/{created['id']}/close",
        headers=auth_headers(member),
    )
    assert first.status_code == 200
    second = client.post(
        f"/api/support/tickets/{created['id']}/close",
        headers=auth_headers(member),
    )
    assert second.status_code == 200
    assert second.json()["status"] == "closed"
    assert second.json()["updated_at"] == first.json()["updated_at"]
    notes = [
        n for n in _inbox(client, operator)
        if n["kind"] == "support_ticket_closed"
    ]
    assert len(notes) == 1


def test_user_closed_ticket_refuses_replies(client, member):
    created = _create(client, member)
    client.post(
        f"/api/support/tickets/{created['id']}/close",
        headers=auth_headers(member),
    )
    resp = client.post(
        f"/api/support/tickets/{created['id']}/messages",
        json={"body": "One more thing…"},
        headers=auth_headers(member),
    )
    assert resp.status_code == 422
