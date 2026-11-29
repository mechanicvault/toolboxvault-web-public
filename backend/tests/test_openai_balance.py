"""OpenAI balance tracking (sheet row 348, owner 2026-11-24).

Pins:
- The Admin key is WRITE-ONLY: a settings PUT stores it
  (encrypted at rest), the settings view reports only that it
  is set, and no response ever carries the key itself.
- compute_balance: unconfigured / no-baseline states, the
  tracked math (balance − real spend since the top-up), the
  warn/critical status lines, the 30-minute cache (the
  fetcher runs once), and the insufficient_quota stamp
  overriding everything when it postdates the top-up.
- The /admin/openai-balance endpoint is operator-only.
- The System Health AI line leads with the remaining credit
  once tracking is set up.
"""

import itertools
import uuid
from datetime import datetime, timezone

import pytest

from app.core.security import hash_password
from app.modules.billing import entitlements
from app.modules.core import admin_panel, models as core_models, openai_balance, service
from tests.conftest import auth_headers

MECHANIC = "mechanic_technician"
FAKE_KEY = "sk-admin-test-348"


@pytest.fixture(autouse=True)
def _account_numbers(monkeypatch):
    counter = itertools.count(900300)
    monkeypatch.setattr(
        service,
        "_next_account_number",
        lambda _db: f"TV-{next(counter):06d}",
    )


def _make_user(db, email, *, operator=False):
    user = core_models.User(
        id=uuid.uuid4(),
        account_number=f"TV-M-{uuid.uuid4().hex[:6].upper()}",
        email=email,
        name="Balance User",
        password_hash=hash_password("hunter2hunter"),
        password_login_enabled=True,
        account_types=[MECHANIC],
        is_operator=operator,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture()
def operator(db):
    return _make_user(db, "op@example.com", operator=True)


@pytest.fixture()
def plain(db):
    return _make_user(db, "plain@example.com")


def _setup_tracking(db, *, balance=100.0, as_of="2026-11-20", warn=None, crit=None):
    openai_balance.set_admin_key(db, FAKE_KEY)
    openai_balance.set_balance_config(db, balance, as_of)
    if warn is not None:
        entitlements.set_setting(db, openai_balance.WARN_KEY, warn)
    if crit is not None:
        entitlements.set_setting(db, openai_balance.CRITICAL_KEY, crit)
    db.commit()


# -- the key is write-only ---------------------------------------------------


def test_admin_key_stored_encrypted_and_never_served(client, db, operator):
    resp = client.put(
        "/api/admin/settings",
        json={"ai_openai_admin_key": FAKE_KEY},
        headers=auth_headers(operator),
    )
    assert resp.status_code == 200
    view = resp.json()["ai"]
    assert view["openai_admin_key_set"] is True
    assert FAKE_KEY not in resp.text
    stored = entitlements.get_setting(db, openai_balance.ADMIN_KEY_ENC_KEY, "")
    assert stored and FAKE_KEY not in stored  # encrypted at rest
    assert openai_balance._admin_key(db) == FAKE_KEY  # round-trips server-side

    cleared = client.put(
        "/api/admin/settings",
        json={"ai_openai_admin_key_clear": True},
        headers=auth_headers(operator),
    )
    assert cleared.json()["ai"]["openai_admin_key_set"] is False


def test_settings_thresholds_must_be_ordered(client, db, operator):
    resp = client.put(
        "/api/admin/settings",
        json={"ai_credit_warn_usd": 5, "ai_credit_critical_usd": 10},
        headers=auth_headers(operator),
    )
    assert resp.status_code == 400


# -- compute_balance ---------------------------------------------------------


def test_unconfigured_and_no_baseline_states(db):
    assert openai_balance.compute_balance(db)["state"] == "unconfigured"
    openai_balance.set_admin_key(db, FAKE_KEY)
    db.commit()
    assert openai_balance.compute_balance(db)["state"] == "no_baseline"


def test_tracked_math_and_thresholds(db):
    _setup_tracking(db, balance=100.0)
    spent = {"value": 30.0}
    answer = openai_balance.compute_balance(
        db, fetcher=lambda key, s, e: spent["value"]
    )
    assert answer["state"] == "tracked"
    assert answer["remaining_usd"] == 70.0
    assert answer["spent_usd"] == 30.0
    assert answer["status"] == "ok"

    openai_balance_fresh = openai_balance.compute_balance(
        db, force=True, fetcher=lambda key, s, e: 80.0
    )
    assert openai_balance_fresh["remaining_usd"] == 20.0
    assert openai_balance_fresh["status"] == "watch"  # under the $25 warn line

    deep = openai_balance.compute_balance(
        db, force=True, fetcher=lambda key, s, e: 95.0
    )
    assert deep["remaining_usd"] == 5.0
    assert deep["status"] == "check"  # under the $10 critical line


def test_cache_serves_without_refetch(db):
    _setup_tracking(db)
    calls = []

    def counting_fetcher(key, s, e):
        calls.append(1)
        return 10.0

    openai_balance.compute_balance(db, fetcher=counting_fetcher)
    openai_balance.compute_balance(db, fetcher=counting_fetcher)
    assert len(calls) == 1  # second call answered from the cache


def test_quota_stamp_overrides_after_topup(db):
    _setup_tracking(db, balance=100.0, as_of="2026-11-20")
    openai_balance.note_quota_error(db)
    db.commit()
    answer = openai_balance.compute_balance(
        db, fetcher=lambda key, s, e: 1.0
    )
    assert answer["state"] == "out_of_credits"
    assert answer["status"] == "check"


def test_fetch_failure_serves_stale_cache(db):
    _setup_tracking(db)
    openai_balance.compute_balance(db, fetcher=lambda key, s, e: 10.0)

    def boom(key, s, e):
        raise RuntimeError("network down")

    answer = openai_balance.compute_balance(db, force=True, fetcher=boom)
    assert answer["state"] == "stale"
    assert answer["remaining_usd"] == 90.0


# -- the endpoint + the health line ------------------------------------------


def test_balance_endpoint_status_for_all_full_for_operators(client, db, operator, plain):
    # The bulb hangs in EVERY logged-in account's header
    # (owner's correction 2026-11-24): any signed-in user may
    # read the STATUS; the amounts stay operator-only.
    assert client.get("/api/admin/openai-balance").status_code == 401
    plain_resp = client.get(
        "/api/admin/openai-balance", headers=auth_headers(plain)
    )
    assert plain_resp.status_code == 200
    assert plain_resp.json() == {"state": "unconfigured", "status": "unknown"}
    resp = client.get("/api/admin/openai-balance", headers=auth_headers(operator))
    assert resp.status_code == 200
    assert resp.json()["state"] == "unconfigured"


def test_health_line_leads_with_remaining_credit(db, monkeypatch):
    _setup_tracking(db, balance=100.0)
    monkeypatch.setattr(
        openai_balance, "fetch_spend_usd", lambda key, s, e: 42.5
    )
    now = datetime.now(timezone.utc)
    windows = {"last_30_days": (now.replace(day=1), now)}
    line = admin_panel._check_ai(db, windows)
    assert line["value"] == "$57.50 credit left"
    assert "spent since the 2026-11-20 top-up" in line["detail"]
    assert line["status"] == "ok"
