"""Teaser mode + the registration gate (owner order,
2026-10-26; OPEN SIGNUP, owner order 2026-11-09; DECOUPLED,
owner order 2026-11-30).

The teaser switch seats the public front door and nothing
else. The registration gate is its own switch (signup.open):
while registrations are CLOSED, both creation doors (email
signup and social find-or-create) refuse a caller without
the unlock — no account is created at any rung — and WITH
the unlock (the code, traded for the cookie) the account is
born normal, the full site, as the gate always granted. A
wrong code is an honest refusal at the unlock endpoint. The
code itself must never appear in any public response. With
registrations open (the code default), signup behaves
exactly as it did before the teaser existed, teaser or not.
"""

import itertools
import uuid

import pytest
from starlette.requests import Request

from app.core.security import create_signup_unlock_token, hash_password
from app.modules.billing import entitlements
from app.modules.core import models as core_models
from app.modules.core import oauth_routes, service, teaser


@pytest.fixture(autouse=True)
def _allocator(monkeypatch):
    """Stub the account-number sequence (a Postgres sequence in
    production; SQLite tests stub it, like test_account_types)."""
    counter = itertools.count(900)
    monkeypatch.setattr(
        service,
        "_next_account_number",
        lambda _db: f"TV-M-{next(counter):06d}",
    )

SIGNUP = {
    "email": "gate@example.com",
    "name": "Gate Walker",
    "username": "Gate Walker",
    "password": "secret1",
    "account_types": ["mechanic_technician"],
    "country": "US",
    "currency": "USD",
    "locale": "en",
}


def _teaser_on(db):
    entitlements.set_setting(db, teaser.ENABLED_KEY, True)


def _registrations_closed(db):
    entitlements.set_setting(db, teaser.OPEN_KEY, False)


def _request_with_cookie(token: str | None) -> Request:
    headers = [(b"cookie", f"{teaser.UNLOCK_COOKIE}={token}".encode())] if token else []
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers})


def _drop_form_stamp(client):
    """Row 383's fill-time trap stamps a fresh form cookie on the
    gate read and refuses an instant submission — by design.
    These tests are about the teaser gate, not the trap (the
    trap has its own file), so the stamp is dropped before
    signing up."""
    client.cookies.set("tv-signup-form", "")



def _user_count(db) -> int:
    return db.query(core_models.User).count()


# -- default posture ---------------------------------------------------


def test_signup_open_by_default(client, db):
    gate = client.get("/api/core/signup-gate")
    assert gate.status_code == 200
    assert gate.json() == {
        "teaser_mode": False,
        "registrations_open": True,
        "unlocked": False,
        "turnstile_site_key": "",
    }
    landing = client.get("/api/core/landing")
    assert landing.json()["teaser_mode"] is False
    _drop_form_stamp(client)
    assert client.post("/api/core/signup", json=SIGNUP).status_code == 201


# -- the locked door ----------------------------------------------------


def test_teaser_alone_no_longer_gates_signup(client, db):
    # The 2026-11-30 decoupling: the teaser switch seats the
    # front door only. With registrations at their open
    # default, a teaser-on signup is an ordinary full signup.
    _teaser_on(db)
    gate = client.get("/api/core/signup-gate")
    assert gate.json() == {
        "teaser_mode": True,
        "registrations_open": True,
        "unlocked": False,
        "turnstile_site_key": "",
    }
    _drop_form_stamp(client)
    created = client.post("/api/core/signup", json=SIGNUP)
    assert created.status_code == 201
    assert created.json()["tier"] == "normal"


def test_registrations_closed_refuses_signup_without_the_code(client, db):
    # The production posture after 2026-11-30: teaser page
    # down, registrations closed. No unlock — no account, at
    # any rung.
    _registrations_closed(db)
    gate = client.get("/api/core/signup-gate")
    assert gate.json() == {
        "teaser_mode": False,
        "registrations_open": False,
        "unlocked": False,
        "turnstile_site_key": "",
    }
    before = _user_count(db)
    _drop_form_stamp(client)
    refused = client.post("/api/core/signup", json=SIGNUP)
    assert refused.status_code == 403
    assert refused.json()["detail"]["code"] == "signup_closed"
    assert _user_count(db) == before
    assert service.get_user_by_email(db, SIGNUP["email"]) is None


def test_landing_reports_teaser_without_leaking_the_code(client, db):
    _teaser_on(db)
    landing = client.get("/api/core/landing")
    assert landing.json()["teaser_mode"] is True
    assert teaser.DEFAULT_GATE_CODE not in landing.text
    gate = client.get("/api/core/signup-gate")
    assert teaser.DEFAULT_GATE_CODE not in gate.text


def test_unlock_wrong_code_then_right_code(client, db):
    _teaser_on(db)
    _registrations_closed(db)
    wrong = client.post("/api/core/signup-unlock", json={"code": "0000"})
    assert wrong.status_code == 403
    assert wrong.json()["detail"]["code"] == "invalid_gate_code"
    assert teaser.DEFAULT_GATE_CODE not in wrong.text
    # Still un-unlocked after the wrong try — and a signup from
    # this browser is refused outright: while registrations
    # are closed there is no no-code outcome at any rung.
    assert client.get("/api/core/signup-gate").json()["unlocked"] is False
    _drop_form_stamp(client)
    refused = client.post("/api/core/signup", json=SIGNUP)
    assert refused.status_code == 403
    assert refused.json()["detail"]["code"] == "signup_closed"

    right = client.post(
        "/api/core/signup-unlock", json={"code": teaser.DEFAULT_GATE_CODE}
    )
    assert right.status_code == 200
    assert right.json() == {
        "teaser_mode": True,
        "registrations_open": False,
        "unlocked": True,
        "turnstile_site_key": "",
    }
    cookie = right.headers.get("set-cookie", "")
    assert teaser.UNLOCK_COOKIE in cookie and "HttpOnly" in cookie
    # The TestClient keeps the cookie jar: the door now opens end to end.
    assert client.get("/api/core/signup-gate").json()["unlocked"] is True
    _drop_form_stamp(client)
    full = client.post(
        "/api/core/signup", json={**SIGNUP, "email": "gate-full@example.com", "username": "Gate Full"}
    )
    assert full.status_code == 201
    assert full.json()["tier"] == "normal"


def test_unlock_endpoint_when_registrations_open(client, db):
    # No code is checked at all while registrations are open —
    # the endpoint answers unlocked and sets nothing.
    answer = client.post(
        "/api/core/signup-unlock", json={"code": teaser.DEFAULT_GATE_CODE}
    )
    assert answer.status_code == 200
    assert answer.json() == {
        "teaser_mode": False,
        "registrations_open": True,
        "unlocked": True,
        "turnstile_site_key": "",
    }
    assert "set-cookie" not in answer.headers


def test_opening_registrations_restores_open_signup(client, db):
    _registrations_closed(db)
    refused = client.post("/api/core/signup", json=SIGNUP)
    assert refused.status_code == 403
    entitlements.set_setting(db, teaser.OPEN_KEY, True)
    assert client.get("/api/core/signup-gate").json()["registrations_open"] is True
    _drop_form_stamp(client)
    full = client.post("/api/core/signup", json=SIGNUP)
    assert full.status_code == 201
    assert full.json()["tier"] == "normal"


# -- the social door ------------------------------------------------------


def test_oauth_closed_gate_bounces_new_identities_but_signin_passes(client, db):
    _registrations_closed(db)
    identity = {"email": "social@example.com", "name": "Social Walker"}
    # A brand-new social identity without the unlock: NO
    # account is created — the door bounces the would-be
    # registrant to the signup page, where the warning and the
    # code field live.
    bounced = oauth_routes._finish(db, identity, request=_request_with_cookie(None))
    assert bounced.status_code == 302
    assert bounced.headers["location"].endswith("/signup")
    assert service.get_user_by_email(db, identity["email"]) is None
    # A new identity WITH the unlock: born normal, the full site.
    identity2 = {"email": "social-full@example.com", "name": "Social Full"}
    allowed = oauth_routes._finish(
        db,
        identity2,
        request=_request_with_cookie(create_signup_unlock_token()),
    )
    assert "/auth/callback" in allowed.headers["location"]
    user2 = service.get_user_by_email(db, identity2["email"])
    assert user2 is not None and user2.tier == "normal"
    # And once an account exists — even a downloads-level one
    # from the open-signup era — social sign-in needs no unlock
    # and never moves its rung.
    legacy = service.create_oauth_user(
        db, "social-legacy@example.com", "Social Legacy", tier="downloads"
    )
    again = oauth_routes._finish(
        db,
        {"email": legacy.email, "name": "Social Legacy"},
        request=_request_with_cookie(None),
    )
    assert "/auth/callback" in again.headers["location"]
    assert service.get_user_by_email(db, legacy.email).tier == "downloads"


# -- operator controls ----------------------------------------------------


def _operator(db):
    user = core_models.User(
        id=uuid.uuid4(),
        account_number="TV-M-000001",
        email="teaser-op@example.com",
        name="Teaser Op",
        password_hash=hash_password("operator-password"),
        password_login_enabled=True,
        account_types=["mechanic_technician"],
        is_operator=True,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_admin_settings_flip_switch_and_set_custom_code(client, db):
    from tests.conftest import auth_headers

    op = _operator(db)
    headers = auth_headers(op)
    view = client.get("/api/admin/settings", headers=headers)
    assert view.json()["teaser"] == {
        "enabled": False,
        "signup_open": True,
        "gate_code_custom": False,
        "video_set": False,
        "video_name": "",
    }

    saved = client.put(
        "/api/admin/settings",
        headers=headers,
        json={
            "teaser_enabled": True,
            "teaser_gate_code": "97531",
            "signup_open": False,
        },
    )
    assert saved.status_code == 200
    assert saved.json()["teaser"] == {
        "enabled": True,
        "signup_open": False,
        "gate_code_custom": True,
        "video_set": False,
        "video_name": "",
    }
    # The code itself is never echoed back, anywhere in the view.
    assert "97531" not in saved.text
    # The default code is dead; the custom code opens the door.
    assert (
        client.post("/api/core/signup-unlock", json={"code": "4823"}).status_code
        == 403
    )
    assert (
        client.post("/api/core/signup-unlock", json={"code": "97531"}).status_code
        == 200
    )


def test_admin_settings_refuses_a_too_short_code(client, db):
    from tests.conftest import auth_headers

    op = _operator(db)
    refused = client.put(
        "/api/admin/settings",
        headers=auth_headers(op),
        json={"teaser_gate_code": "abc"},
    )
    assert refused.status_code == 422
    assert teaser.gate_code(db) == teaser.DEFAULT_GATE_CODE


# -- the teaser video slot ------------------------------------------------


def _fake_storage(monkeypatch, *, content_type="video/mp4", magic=b"ftyp"):
    """Stub the storage singleton the way the codebase's other
    upload tests do: presigns are fake URLs, HEAD reports the
    given type, the prefix read carries (or omits) the MP4 magic,
    deletes are recorded."""
    from app.core import storage as storage_module
    from app.core.storage import StoredObject

    deleted: list[str] = []
    monkeypatch.setattr(
        storage_module.storage,
        "presigned_put_url",
        lambda key, ct, expires_in=900: f"https://storage.invalid/put/{key}",
    )
    monkeypatch.setattr(
        storage_module.storage,
        "presigned_get_url",
        lambda key, expires_in=3600: f"https://storage.invalid/get/{key}",
    )
    monkeypatch.setattr(
        storage_module.storage,
        "head",
        lambda key: StoredObject(
            key=key,
            size_bytes=1024,
            content_type=(
                content_type if key.startswith(teaser.VIDEO_KEY_PREFIX)
                else "image/webp"
            ),
        ),
    )
    monkeypatch.setattr(
        storage_module.storage,
        "fetch_prefix",
        lambda key, length=512: b"\x00\x00\x00\x18" + magic + b"isom",
    )
    monkeypatch.setattr(storage_module.storage, "delete", deleted.append)
    return deleted


def _set_video_via_api(client, headers, name="teaser-one.mp4"):
    url = client.post(
        "/api/admin/settings/teaser-video/upload-url",
        headers=headers,
        json={
            "kind": "video",
            "filename": name,
            "content_type": "video/mp4",
            "size_bytes": 1024,
        },
    )
    assert url.status_code == 200, url.text
    key = url.json()["key"]
    done = client.post(
        "/api/admin/settings/teaser-video/complete",
        headers=headers,
        json={"key": key, "poster_key": "", "name": name},
    )
    assert done.status_code == 200, done.text
    return key, done


def test_teaser_video_upload_url_validation(client, db, monkeypatch):
    from tests.conftest import auth_headers

    _fake_storage(monkeypatch)
    headers = auth_headers(_operator(db))
    # Not an MP4 → refused before any URL is minted.
    refused = client.post(
        "/api/admin/settings/teaser-video/upload-url",
        headers=headers,
        json={
            "kind": "video",
            "filename": "clip.mov",
            "content_type": "video/quicktime",
            "size_bytes": 1024,
        },
    )
    assert refused.status_code == 422
    # Over the series' 10 MiB cap → refused.
    oversize = client.post(
        "/api/admin/settings/teaser-video/upload-url",
        headers=headers,
        json={
            "kind": "video",
            "filename": "big.mp4",
            "content_type": "video/mp4",
            "size_bytes": teaser.VIDEO_MAX_BYTES + 1,
        },
    )
    assert oversize.status_code == 422
    # A good ask mints a key under the teaser namespace.
    ok = client.post(
        "/api/admin/settings/teaser-video/upload-url",
        headers=headers,
        json={
            "kind": "video",
            "filename": "teaser-one.mp4",
            "content_type": "video/mp4",
            "size_bytes": 1024,
        },
    )
    assert ok.status_code == 200
    assert ok.json()["key"].startswith(teaser.VIDEO_KEY_PREFIX)
    # Signed-out callers get nothing.
    assert (
        client.post(
            "/api/admin/settings/teaser-video/upload-url",
            json={
                "kind": "video",
                "filename": "x.mp4",
                "content_type": "video/mp4",
                "size_bytes": 1,
            },
        ).status_code
        in (401, 403)
    )


def test_teaser_video_set_replace_clear_and_landing_urls(client, db, monkeypatch):
    from tests.conftest import auth_headers

    deleted = _fake_storage(monkeypatch)
    headers = auth_headers(_operator(db))
    _teaser_on(db)
    # Empty slot: the landing carries no video trace.
    landing = client.get("/api/core/landing").json()
    assert landing["teaser_video_url"] == "" and landing["teaser_poster_url"] == ""

    key_one, done = _set_video_via_api(client, headers)
    assert done.json()["teaser"]["video_set"] is True
    assert done.json()["teaser"]["video_name"] == "teaser-one.mp4"
    landing = client.get("/api/core/landing").json()
    assert landing["teaser_video_url"] == f"https://storage.invalid/get/{key_one}"

    # Replace: the settings move and the OLD object is deleted.
    key_two, done = _set_video_via_api(client, headers, name="teaser-two.mp4")
    assert done.json()["teaser"]["video_name"] == "teaser-two.mp4"
    assert key_one in deleted
    landing = client.get("/api/core/landing").json()
    assert landing["teaser_video_url"] == f"https://storage.invalid/get/{key_two}"

    # Teaser OFF: the landing must not carry the video at all —
    # switch-off means the pre-teaser build, exactly.
    entitlements.set_setting(db, teaser.ENABLED_KEY, False)
    landing = client.get("/api/core/landing").json()
    assert landing["teaser_video_url"] == "" and landing["teaser_poster_url"] == ""
    entitlements.set_setting(db, teaser.ENABLED_KEY, True)

    # Clear: slot empties, the object is deleted, URLs vanish.
    cleared = client.delete("/api/admin/settings/teaser-video", headers=headers)
    assert cleared.status_code == 200
    assert cleared.json()["teaser"]["video_set"] is False
    assert key_two in deleted
    landing = client.get("/api/core/landing").json()
    assert landing["teaser_video_url"] == ""


def test_teaser_video_complete_rejects_a_fake_mp4(client, db, monkeypatch):
    from tests.conftest import auth_headers

    _fake_storage(monkeypatch, magic=b"XXXX")  # no ftyp box
    headers = auth_headers(_operator(db))
    url = client.post(
        "/api/admin/settings/teaser-video/upload-url",
        headers=headers,
        json={
            "kind": "video",
            "filename": "fake.mp4",
            "content_type": "video/mp4",
            "size_bytes": 1024,
        },
    )
    refused = client.post(
        "/api/admin/settings/teaser-video/complete",
        headers=headers,
        json={"key": url.json()["key"], "poster_key": "", "name": "fake.mp4"},
    )
    assert refused.status_code == 422
    assert teaser.video_state(db)["set"] is False
    # A key outside the teaser namespace is refused outright.
    alien = client.post(
        "/api/admin/settings/teaser-video/complete",
        headers=headers,
        json={"key": "someone/else/video.mp4", "poster_key": "", "name": "x"},
    )
    assert alien.status_code == 422


# -- the rate limit (LAST in the file: it spends the shared IP budget) ----


def test_unlock_attempts_are_rate_limited(client, db):
    _registrations_closed(db)
    statuses = [
        client.post("/api/core/signup-unlock", json={"code": "0000"}).status_code
        for _ in range(8)
    ]
    assert 429 in statuses
    # While limited, even the RIGHT code is refused — the pause is
    # the protection, not the answer.
    limited = client.post(
        "/api/core/signup-unlock", json={"code": teaser.DEFAULT_GATE_CODE}
    )
    assert limited.status_code == 429
    assert limited.headers.get("retry-after")


@pytest.fixture(autouse=True)
def _reset_unlock_limiter(db):
    """The unlock limiter is a process-wide singleton keyed by IP;
    keep this file's earlier tests from spending each other's
    budget (the rate-limit test itself runs last)."""
    from app.core.rate_limit import signup_unlock_rate_limiter

    signup_unlock_rate_limiter.clear_all(db)
    yield
    signup_unlock_rate_limiter.clear_all(db)
