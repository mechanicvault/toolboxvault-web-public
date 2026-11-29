"""Sheet row 383: visitor-side spam safeguards on the signup door.

Four layers, all visitor-side (the door only creates accounts —
a registered user never meets them):

1. A per-IP request budget (10/hour) on signup attempts.
2. A honeypot field the real form renders invisible; filled = bot.
3. A fill-time trap: the gate read stamps the browser with a
   signed form cookie; a submission inside 3 seconds of the
   stamp (or with a forged/expired stamp) is a replay. No stamp
   (a client that never loaded the door) is the legacy path —
   the always-on layers still bind it.
4. Cloudflare Turnstile while armed (both keys configured):
   the browser's token is verified server-side.

Signup payloads here are minimal valid ones (name/email/
username/password); each test gets a fresh database, so the
per-IP budget counts only its own attempts.
"""

import itertools
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.core import turnstile
from app.core.config import settings
from app.modules.core import service

BASE = {
    "name": "Spam Tester",
    "password": "hunter22",
}


@pytest.fixture(autouse=True)
def allocator(monkeypatch):
    """Stub the Postgres sequence allocator with an incrementing
    plain number (the suite's standing pattern for HTTP signups
    on SQLite — see test_account_types.py)."""
    counter = itertools.count(100)
    monkeypatch.setattr(
        service,
        "_next_account_number",
        lambda _db: f"TV-{next(counter):06d}",
    )


def _payload(n: int, **extra):
    body = {
        **BASE,
        "email": f"tester{n}@example.com",
        "username": f"tester{n}",
    }
    body.update(extra)
    return body


def test_gate_carries_site_key_and_stamps_form_cookie(client):
    response = client.get("/api/core/signup-gate")
    assert response.status_code == 200
    # Unarmed by default in the suite: no widget key handed out.
    assert response.json()["turnstile_site_key"] == ""
    assert "tv-signup-form=" in response.headers.get("set-cookie", "")


def test_plain_signup_still_works(client):
    # The legacy path: no form cookie, no traps tripped, unarmed.
    assert client.post("/api/core/signup", json=_payload(1)).status_code == 201


def test_honeypot_filled_is_rejected(client):
    response = client.post(
        "/api/core/signup", json=_payload(2, website="http://spam.example")
    )
    assert response.status_code == 400


def test_fresh_form_cookie_is_too_fast(client):
    client.get("/api/core/signup-gate")  # stamps the form cookie
    response = client.post("/api/core/signup", json=_payload(3))
    assert response.status_code == 400


def test_aged_form_cookie_passes(client):
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "purpose": "signup_form",
            "iat": now - timedelta(seconds=30),
            "exp": now + timedelta(hours=1),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    client.cookies.set("tv-signup-form", token)
    assert client.post("/api/core/signup", json=_payload(4)).status_code == 201


def test_forged_form_cookie_is_rejected(client):
    client.cookies.set("tv-signup-form", "not-a-real-token")
    response = client.post("/api/core/signup", json=_payload(5))
    assert response.status_code == 400


def test_per_ip_budget_caps_mass_signup(client):
    for n in range(10, 20):
        assert (
            client.post("/api/core/signup", json=_payload(n)).status_code == 201
        )
    response = client.post("/api/core/signup", json=_payload(99))
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) >= 1


def test_turnstile_armed_requires_a_passing_token(client, monkeypatch):
    monkeypatch.setattr(settings, "turnstile_site_key", "site-key")
    monkeypatch.setattr(settings, "turnstile_secret_key", "secret-key")
    # The gate now hands the widget key out.
    assert client.get("/api/core/signup-gate").json()[
        "turnstile_site_key"
    ] == "site-key"
    # The gate read also stamped a FRESH form cookie, which the
    # fill-time trap would (rightly) refuse — age it out so the
    # Turnstile layer is what decides the attempts below.
    now = datetime.now(timezone.utc)
    client.cookies.set(
        "tv-signup-form",
        jwt.encode(
            {
                "purpose": "signup_form",
                "iat": now - timedelta(seconds=30),
                "exp": now + timedelta(hours=1),
            },
            settings.jwt_secret,
            algorithm=settings.jwt_algorithm,
        ),
    )
    # No token at all: refused.
    assert client.post("/api/core/signup", json=_payload(30)).status_code == 400
    # A token Cloudflare rejects: refused.
    monkeypatch.setattr(turnstile, "verify", lambda token, ip="": False)
    assert (
        client.post(
            "/api/core/signup", json=_payload(31, turnstile_token="tok")
        ).status_code
        == 400
    )
    # A token Cloudflare accepts: through.
    monkeypatch.setattr(turnstile, "verify", lambda token, ip="": True)
    assert (
        client.post(
            "/api/core/signup", json=_payload(32, turnstile_token="tok")
        ).status_code
        == 201
    )


def test_turnstile_outage_is_a_503_not_an_accusation(client, monkeypatch):
    monkeypatch.setattr(settings, "turnstile_site_key", "site-key")
    monkeypatch.setattr(settings, "turnstile_secret_key", "secret-key")

    def _down(token, ip=""):
        raise turnstile.TurnstileUnavailable("no route")

    monkeypatch.setattr(turnstile, "verify", _down)
    response = client.post(
        "/api/core/signup", json=_payload(40, turnstile_token="tok")
    )
    assert response.status_code == 503
