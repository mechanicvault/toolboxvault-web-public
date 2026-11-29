"""Feedback boards — the NEW badge for unviewed updates (row 386).

Pins: a new post badges nobody (its author just made it, and
nobody else is in the conversation yet); a comment from
someone else badges the post for its AUTHOR; the commenter's
own list stays clean; a bystander who never joined the thread
sees no badge; opening the post clears it; a status change
badges it again for the author AND for an earlier commenter;
a vote is not an update and never badges.
"""

import uuid

import pytest

from app.modules.core import models as core_models
from tests.conftest import auth_headers

MECHANIC = "mechanic_technician"


def _make_user(db, account_number, email, name="Fb User", role="user"):
    user = core_models.User(
        id=uuid.uuid4(),
        account_number=account_number,
        email=email,
        name=name,
        username=name,
        username_key="".join(
            ch for ch in (name + email).lower() if ch.isalnum()
        )[:32],
        password_hash="not-a-real-hash",
        account_types=[MECHANIC],
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture()
def poster(db):
    return _make_user(db, "TV-M-000801", "unv-poster@example.com", "Pete Poster")


@pytest.fixture()
def other(db):
    return _make_user(db, "TV-M-000802", "unv-other@example.com", "Olga Other")


@pytest.fixture()
def bystander(db):
    return _make_user(db, "TV-M-000803", "unv-by@example.com", "Bob Bystander")


@pytest.fixture()
def moderator(db):
    return _make_user(
        db, "TV-M-000809", "unv-mod@example.com", "Maude Mod", role="moderator"
    )


def _post(client, user, title="App crashes on save"):
    resp = client.post(
        "/api/feedback/posts",
        json={"board": "bug", "title": title, "body": "Steps to reproduce."},
        headers=auth_headers(user),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _flag(client, user, post_id):
    resp = client.get("/api/feedback/boards/bug", headers=auth_headers(user))
    assert resp.status_code == 200, resp.text
    rows = [p for p in resp.json() if p["id"] == post_id]
    assert len(rows) == 1
    return rows[0]["has_unviewed_update"]


def _comment(client, user, post_id, body="Same here — happens on save."):
    resp = client.post(
        f"/api/feedback/posts/{post_id}/comments",
        json={"body": body},
        headers=auth_headers(user),
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


def test_new_post_badges_nobody(client, poster, other):
    post = _post(client, poster)
    assert post["has_unviewed_update"] is False
    assert _flag(client, poster, post["id"]) is False
    assert _flag(client, other, post["id"]) is False


def test_comment_badges_author_until_they_open(client, poster, other, bystander):
    post = _post(client, poster)
    _comment(client, other, post["id"])
    # The author has an unviewed update; the commenter does
    # not badge themselves; the bystander never joined.
    assert _flag(client, poster, post["id"]) is True
    assert _flag(client, other, post["id"]) is False
    assert _flag(client, bystander, post["id"]) is False
    # Opening the post clears it.
    detail = client.get(
        f"/api/feedback/posts/{post['id']}", headers=auth_headers(poster)
    )
    assert detail.status_code == 200, detail.text
    assert _flag(client, poster, post["id"]) is False


def test_status_change_badges_author_and_commenter(client, poster, other, moderator):
    post = _post(client, poster)
    _comment(client, other, post["id"])
    # Both participants open the thread, clearing their badges.
    for user in (poster, other):
        resp = client.get(
            f"/api/feedback/posts/{post['id']}", headers=auth_headers(user)
        )
        assert resp.status_code == 200, resp.text
    assert _flag(client, poster, post["id"]) is False
    assert _flag(client, other, post["id"]) is False
    resp = client.post(
        f"/api/feedback/posts/{post['id']}/status",
        json={"status": "planned"},
        headers=auth_headers(moderator),
    )
    assert resp.status_code == 200, resp.text
    assert _flag(client, poster, post["id"]) is True
    assert _flag(client, other, post["id"]) is True


def test_vote_is_not_an_update(client, poster, other):
    post = _post(client, poster)
    resp = client.post(
        f"/api/feedback/posts/{post['id']}/vote", headers=auth_headers(other)
    )
    assert resp.status_code == 200, resp.text
    assert _flag(client, poster, post["id"]) is False
