"""Forum thread audiences (sheet row 439, owner 2026-11-29).

Pins:
- A moderator opening a thread chooses its audience: public
  (default), members, or moderators. The choice persists and
  rides the thread payload.
- A non-moderator's audience field is ignored — their threads
  are always public.
- Reading follows the audience at the one choke point:
  anonymous visitors read public threads only (list, detail,
  search, category counts); signed-in members add members-only
  threads; moderators and above read all three.
- A hidden thread 404s by direct link for a viewer outside its
  audience, and never leaks through category counts or the
  latest-thread line.
"""

import uuid

import pytest

from app.modules.billing import entitlements
from app.modules.core import models as core_models
from app.modules.messaging import spam
from tests.conftest import auth_headers


@pytest.fixture(autouse=True)
def _roomy_thread_budget(db):
    """The read-matrix tests open several threads from one
    account — lift the anti-spam thread caps so the budget
    (pinned by test_forum.py) never masks an audience result."""
    config = {
        "tiers": {
            tier: {"new_threads_per_hour": 50, "new_threads_per_day": 200}
            for tier in ("0", "1", "2", "3")
        }
    }
    entitlements.set_setting(db, spam.CONFIG_KEY, config)

MECHANIC = "mechanic_technician"
SHOP = "shop_company"


def _make_user(db, account_number, email, account_types, *, name, role="user"):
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
        account_types=account_types,
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture()
def member(db):
    return _make_user(
        db, "TV-M-002101", "amember@example.com", [MECHANIC], name="Amy Member"
    )


@pytest.fixture()
def other_member(db):
    return _make_user(
        db, "TV-S-002102", "aother@example.com", [SHOP], name="Ollie Other"
    )


@pytest.fixture()
def moderator(db):
    return _make_user(
        db,
        "TV-M-002103",
        "amod@example.com",
        [MECHANIC],
        name="Mo Moderator",
        role="moderator",
    )


@pytest.fixture()
def operator(db):
    user = _make_user(
        db, "TV-M-002104", "aop@example.com", [MECHANIC], name="Olive Operator"
    )
    user.is_operator = True
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture()
def category(client, operator):
    response = client.post(
        "/api/forum/admin/categories",
        json={"name": "Audience Room", "description": "", "sort_order": 0},
        headers=auth_headers(operator),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _thread(client, user, category_id, **fields):
    payload = {
        "category_id": category_id,
        "title": fields.pop("title", "Audience thread"),
        "body": fields.pop("body", "Opening post body."),
    }
    payload.update(fields)
    response = client.post(
        "/api/forum/threads", json=payload, headers=auth_headers(user)
    )
    assert response.status_code == 201, response.text
    return response.json()


def _listed_ids(client, category_id, headers=None):
    url = (
        f"/api/forum/categories/{category_id}/threads"
        if headers
        else f"/api/forum/public/categories/{category_id}/threads"
    )
    response = client.get(url, headers=headers or {})
    assert response.status_code == 200, response.text
    return {row["id"] for row in response.json()}


def test_moderator_choice_persists_and_defaults_public(
    client, category, moderator
):
    chosen = _thread(
        client, moderator, category["id"], audience="members"
    )
    assert chosen["audience"] == "members"
    plain = _thread(client, moderator, category["id"], title="Plain one")
    assert plain["audience"] == "public"


def test_member_audience_field_is_ignored(client, category, member):
    forced = _thread(
        client, member, category["id"], audience="moderators"
    )
    assert forced["audience"] == "public"


def test_audience_read_matrix(client, category, moderator, member):
    public_t = _thread(
        client, moderator, category["id"], title="For everyone"
    )
    members_t = _thread(
        client,
        moderator,
        category["id"],
        title="For members",
        audience="members",
    )
    mods_t = _thread(
        client,
        moderator,
        category["id"],
        title="For moderators",
        audience="moderators",
    )

    # Anonymous: public only, by list and by direct link.
    assert _listed_ids(client, category["id"]) == {public_t["id"]}
    ok = client.get(f"/api/forum/public/threads/{public_t['id']}")
    assert ok.status_code == 200
    for hidden in (members_t, mods_t):
        resp = client.get(f"/api/forum/public/threads/{hidden['id']}")
        assert resp.status_code == 404

    # Signed-in member: public + members, never moderators.
    headers = auth_headers(member)
    assert _listed_ids(client, category["id"], headers) == {
        public_t["id"],
        members_t["id"],
    }
    resp = client.get(
        f"/api/forum/threads/{members_t['id']}", headers=headers
    )
    assert resp.status_code == 200
    resp = client.get(f"/api/forum/threads/{mods_t['id']}", headers=headers)
    assert resp.status_code == 404

    # Moderator: all three.
    mod_headers = auth_headers(moderator)
    assert _listed_ids(client, category["id"], mod_headers) == {
        public_t["id"],
        members_t["id"],
        mods_t["id"],
    }
    resp = client.get(
        f"/api/forum/threads/{mods_t['id']}", headers=mod_headers
    )
    assert resp.status_code == 200


def test_search_and_counts_follow_audience(
    client, category, moderator, member
):
    _thread(client, moderator, category["id"], title="Open thread")
    _thread(
        client,
        moderator,
        category["id"],
        title="Closed circle",
        audience="moderators",
    )

    anon_hits = client.get(
        "/api/forum/public/search", params={"q": "Closed"}
    )
    assert anon_hits.status_code == 200
    assert anon_hits.json() == []
    member_hits = client.get(
        "/api/forum/search",
        params={"q": "Closed"},
        headers=auth_headers(member),
    )
    assert member_hits.json() == []
    mod_hits = client.get(
        "/api/forum/search",
        params={"q": "Closed"},
        headers=auth_headers(moderator),
    )
    assert len(mod_hits.json()) == 1

    anon_cats = client.get("/api/forum/public/categories")
    assert anon_cats.status_code == 200
    row = next(c for c in anon_cats.json() if c["id"] == category["id"])
    assert row["thread_count"] == 1
    assert row["last_thread_title"] == "Open thread"

    member_cats = client.get(
        "/api/forum/categories", headers=auth_headers(member)
    )
    row = next(c for c in member_cats.json() if c["id"] == category["id"])
    assert row["thread_count"] == 1

    mod_cats = client.get(
        "/api/forum/categories", headers=auth_headers(moderator)
    )
    row = next(c for c in mod_cats.json() if c["id"] == category["id"])
    assert row["thread_count"] == 2
    assert row["last_thread_title"] == "Closed circle"
