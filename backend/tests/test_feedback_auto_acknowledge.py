"""Row 371 (Ryan, 2026-11-25): "When you comment on a bug,
the status should auto change to awknowledged... you reply
with what you need to and mark the status as awknoledged."

Pins:
- the designated assistant's visible reply to an OPEN post
  flips it to acknowledged in the same action — bug board
  and feature board alike;
- nobody else's comment does it: not a member's, not the
  poster's own follow-up, not a moderator's (moderators hold
  the manual lever), and not the assistant's when no
  designation is set;
- the flip only ever moves a post FORWARD out of open — a
  post already planned stays planned when the assistant
  replies again;
- the poster hears about the reply exactly once (the
  comment note) — the flip sends no second status note.
"""

import uuid

import pytest
from sqlalchemy import select

from app.modules.billing import entitlements
from app.modules.core import inbox, models as core_models
from app.modules.feedback import service as feedback_service
from tests.conftest import auth_headers

MECHANIC = "mechanic_technician"


def _make_user(db, account_number, email, name="Ack User", role="user", tier=None):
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
        is_active=True,
    )
    if tier is not None:
        user.tier = tier
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture()
def poster(db):
    return _make_user(db, "TV-M-000911", "ack-poster@example.com", "Pete Poster")


@pytest.fixture()
def assistant(db):
    return _make_user(
        db, "TV-M-000912", "ack-assistant@example.com",
        "Marvin (Toolbox Vault Assistant)",
    )


@pytest.fixture()
def member(db):
    return _make_user(db, "TV-M-000913", "ack-member@example.com", "Mary Member")


@pytest.fixture()
def moderator(db):
    return _make_user(
        db, "TV-M-000914", "ack-mod@example.com", "Maude Mod",
        role="moderator", tier="moderator",
    )


@pytest.fixture()
def designated(db, assistant):
    entitlements.set_setting(
        db, feedback_service.ASSISTANT_USER_ID_SETTING, str(assistant.id)
    )
    return assistant


def _post(client, user, board="bug", title="App crashes on save"):
    response = client.post(
        "/api/feedback/posts",
        json={"board": board, "title": title, "body": "Steps to make it happen..."},
        headers=auth_headers(user),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _comment(client, user, post_id, body="Thanks — what device and browser?"):
    response = client.post(
        f"/api/feedback/posts/{post_id}/comments",
        json={"body": body},
        headers=auth_headers(user),
    )
    assert response.status_code in (200, 201), response.text
    return response.json()


def _status(client, user, post_id):
    response = client.get(
        f"/api/feedback/posts/{post_id}", headers=auth_headers(user)
    )
    assert response.status_code == 200, response.text
    return response.json()["status"]


def _notes(db, user_id, kind):
    return list(
        db.scalars(
            select(core_models.Notification).where(
                core_models.Notification.user_id == user_id,
                core_models.Notification.kind == kind,
            )
        )
    )


def test_assistant_reply_acknowledges_an_open_bug_post(client, poster, designated):
    post = _post(client, poster, board="bug")
    assert post["status"] == "open"
    _comment(client, designated, post["id"])
    assert _status(client, poster, post["id"]) == "acknowledged"


def test_assistant_reply_acknowledges_a_feature_post(client, poster, designated):
    post = _post(client, poster, board="feature", title="Dark mode for reports")
    _comment(client, designated, post["id"])
    assert _status(client, poster, post["id"]) == "acknowledged"


def test_member_comment_leaves_the_post_open(client, poster, member, designated):
    post = _post(client, poster)
    _comment(client, member, post["id"], body="Same here, on my phone too.")
    assert _status(client, poster, post["id"]) == "open"


def test_posters_own_comment_leaves_the_post_open(client, poster, designated):
    post = _post(client, poster)
    _comment(client, poster, post["id"], body="Adding: it happens every save.")
    assert _status(client, poster, post["id"]) == "open"


def test_moderator_comment_leaves_the_post_open(client, poster, moderator, designated):
    post = _post(client, poster)
    _comment(client, moderator, post["id"], body="Looking into this thread.")
    assert _status(client, poster, post["id"]) == "open"


def test_undesignated_assistant_comment_leaves_the_post_open(client, poster, assistant):
    post = _post(client, poster)
    _comment(client, assistant, post["id"])
    assert _status(client, poster, post["id"]) == "open"


def test_reply_never_drags_a_planned_post_back(client, db, poster, moderator, designated):
    post = _post(client, poster)
    feedback_service.set_status(
        db, moderator, uuid.UUID(post["id"]), status="planned"
    )
    _comment(client, designated, post["id"])
    assert _status(client, poster, post["id"]) == "planned"


def test_second_reply_keeps_acknowledged(client, poster, designated):
    post = _post(client, poster)
    _comment(client, designated, post["id"])
    _comment(client, designated, post["id"], body="One more question — which page?")
    assert _status(client, poster, post["id"]) == "acknowledged"


def test_flip_sends_no_second_notification(client, db, poster, designated):
    post = _post(client, poster)
    _comment(client, designated, post["id"])
    assert len(_notes(db, poster.id, inbox.KIND_FEEDBACK_COMMENT)) == 1
    assert _notes(db, poster.id, inbox.KIND_FEEDBACK_STATUS) == []


# -- the status lever after Ryan's decision (amendment) -------------------------


def _set_status(client, user, post_id, status):
    return client.post(
        f"/api/feedback/posts/{post_id}/status",
        json={"status": status},
        headers=auth_headers(user),
    )


def test_designated_assistant_can_move_status_after_a_decision(
    client, db, poster, designated
):
    post = _post(client, poster)
    _comment(client, designated, post["id"])
    assert _status(client, poster, post["id"]) == "acknowledged"
    response = _set_status(client, designated, post["id"], "in_progress")
    assert response.status_code == 200, response.text
    assert _status(client, poster, post["id"]) == "in_progress"
    # The poster hears the decided move the normal way.
    assert len(_notes(db, poster.id, inbox.KIND_FEEDBACK_STATUS)) == 1


def test_plain_member_still_cannot_move_status(client, poster, member, designated):
    post = _post(client, poster)
    response = _set_status(client, member, post["id"], "in_progress")
    assert response.status_code == 403, response.text
    assert _status(client, poster, post["id"]) == "open"


def test_undesignated_assistant_cannot_move_status(client, poster, assistant):
    post = _post(client, poster)
    response = _set_status(client, assistant, post["id"], "in_progress")
    assert response.status_code == 403, response.text


def test_assistant_status_seat_does_not_open_the_urgency_lever(
    client, poster, designated
):
    post = _post(client, poster)
    response = client.post(
        f"/api/feedback/posts/{post['id']}/urgency",
        json={"urgency": "high"},
        headers=auth_headers(designated),
    )
    assert response.status_code == 403, response.text
