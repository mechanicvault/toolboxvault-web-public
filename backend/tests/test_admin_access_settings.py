"""Admin → Access Settings, Users mode (sheet rows 340 + 347,
owner 2026-11-24).

Row 340 built the area as the user's own switches worked from
the admin panel. Row 347 is the owner's correction, verbatim:
"the admin can grant user access to things their tier level
normally wouldn't give them. That is the whole point of this
area. Or in reverse to take something away from the users if
the admin chooses to."

Pins (the row-347 model):
- an operator reads the target's FULL matrix: every module on
  the site, its tier entitlement, the admin's verdict, the
  user's own switch, and the effective result;
- an operator's flip writes a VERDICT row (grant/revoke) on
  the target: off revokes an entitled module, on grants an
  unentitled one, and the target's surfaces follow at once;
- clearing a verdict restores the tier default;
- a grant clears the user's stale off-switch (the flip is
  decisive); a revoke cascades through dependencies and the
  matrix names the blocker;
- an always-on module refuses (403 module_always_on), an
  unknown module 404s, an unknown user 404s;
- non-operators are refused on both routes;
- the God account's access is editable only by the God
  account itself (the admin god guard);
- every flip writes its audit row (module.user_override).
"""

import itertools
import uuid

import pytest

from app.modules.core import models as core_models
from app.modules.core import service
from tests.conftest import auth_headers

MECHANIC = "mechanic_technician"


@pytest.fixture(autouse=True)
def _pref_tables(db):
    bind = db.get_bind()
    core_models.UserModulePref.__table__.create(bind=bind, checkfirst=True)
    core_models.AuditLog.__table__.create(bind=bind, checkfirst=True)


@pytest.fixture(autouse=True)
def _account_numbers(monkeypatch):
    counter = itertools.count(903000)
    monkeypatch.setattr(
        service,
        "_next_account_number",
        lambda _db: f"TV-{next(counter):06d}",
    )


def _make_user(db, account_number, email, account_types, **flags):
    user = core_models.User(
        id=uuid.uuid4(),
        account_number=account_number,
        email=email,
        name="Access User",
        password_hash="not-a-real-hash",
        account_types=account_types,
    )
    for key, value in flags.items():
        setattr(user, key, value)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture()
def god(db):
    return _make_user(
        db, "TV-A-000401", "access-god@example.com", [MECHANIC],
        role="community_admin", tier="god", is_operator=True,
    )


@pytest.fixture()
def second_operator(db):
    # An operator by grant, not the God account itself.
    return _make_user(
        db, "TV-A-000402", "access-op@example.com", [MECHANIC],
        is_operator=True,
    )


@pytest.fixture()
def mechanic(db):
    return _make_user(db, "TV-A-000403", "access-mech@example.com", [MECHANIC])


def _get(client, actor, target_id):
    return client.get(
        f"/api/admin/users/{target_id}/module-prefs",
        headers=auth_headers(actor),
    )


def _put(client, actor, target_id, module_id, enabled):
    return client.put(
        f"/api/admin/users/{target_id}/module-prefs/{module_id}",
        json={"enabled": enabled},
        headers=auth_headers(actor),
    )


def _my_module_ids(client, user) -> set[str]:
    resp = client.get("/api/core/my-modules", headers=auth_headers(user))
    assert resp.status_code == 200, resp.text
    return {m["id"] for m in resp.json()}


def test_operator_reads_target_prefs(client, god, mechanic):
    resp = _get(client, god, mechanic.id)
    assert resp.status_code == 200, resp.text
    prefs = resp.json()
    assert prefs, "a mechanic's entitlement list is never empty"
    borrowing = next(p for p in prefs if p["id"] == "borrowing")
    assert borrowing["user_enabled"] is True
    # Row 347: the list is the WHOLE site, not just the
    # account's tier — unentitled modules are present too,
    # marked as such, ready to be granted.
    ai = next(p for p in prefs if p["id"] == "ai_assistant")
    assert ai["tier_entitled"] is False
    assert ai["effective"] is False
    assert ai["override"] is None


def test_non_operator_is_refused(client, mechanic):
    other = mechanic
    assert _get(client, other, other.id).status_code == 403
    assert _put(client, other, other.id, "borrowing", False).status_code == 403


def test_unknown_user_404s(client, god):
    assert _get(client, god, uuid.uuid4()).status_code == 404
    assert _put(client, god, uuid.uuid4(), "borrowing", False).status_code == 404


def test_operator_flip_writes_an_override_for_the_target(client, db, god, mechanic):
    # Row 347: an admin flip is a VERDICT row, not the user's
    # own switch — off revokes an entitled module, on grants.
    assert "borrowing" in _my_module_ids(client, mechanic)
    resp = _put(client, god, mechanic.id, "borrowing", False)
    assert resp.status_code == 200, resp.text
    assert resp.json()["override"] == "revoke"
    assert resp.json()["effective"] is False
    # The target's own surfaces lose it.
    assert "borrowing" not in _my_module_ids(client, mechanic)
    # And the row belongs to the target, not the operator.
    rows = (
        db.query(core_models.UserModuleOverride)
        .filter_by(module_id="borrowing")
        .all()
    )
    assert [r.user_id for r in rows] == [mechanic.id]
    assert rows[0].mode == "revoke"
    # Flip back on: the verdict flips to a grant, access returns.
    resp = _put(client, god, mechanic.id, "borrowing", True)
    assert resp.status_code == 200, resp.text
    assert resp.json()["override"] == "grant"
    assert "borrowing" in _my_module_ids(client, mechanic)


def test_flip_is_audited(client, db, god, mechanic):
    _put(client, god, mechanic.id, "borrowing", False)
    rows = (
        db.query(core_models.AuditLog)
        .filter_by(action="module.user_override", target="borrowing")
        .all()
    )
    assert len(rows) == 1
    assert rows[0].detail["user_id"] == str(mechanic.id)
    assert rows[0].detail["mode"] == "revoke"


def test_always_on_module_refuses(client, god, mechanic):
    resp = _put(client, god, mechanic.id, "inventory", False)
    assert resp.status_code == 403, resp.text
    assert resp.json()["detail"]["code"] == "module_always_on"


def test_unentitled_module_can_be_granted(client, god, mechanic):
    # Row 347 (owner, verbatim): "the admin can grant user
    # access to things their tier level normally wouldn't give
    # them. That is the whole point of this area." ai_assistant
    # carries NO default groups, so the mechanic starts without
    # it — and the admin's flip gives it.
    assert "ai_assistant" not in _my_module_ids(client, mechanic)
    resp = _put(client, god, mechanic.id, "ai_assistant", True)
    assert resp.status_code == 200, resp.text
    assert resp.json()["override"] == "grant"
    assert resp.json()["tier_entitled"] is False
    assert resp.json()["effective"] is True
    assert "ai_assistant" in _my_module_ids(client, mechanic)
    # And the reverse takes it away again.
    resp = _put(client, god, mechanic.id, "ai_assistant", False)
    assert resp.status_code == 200, resp.text
    assert "ai_assistant" not in _my_module_ids(client, mechanic)


def test_clearing_a_verdict_restores_the_tier_default(client, god, mechanic):
    _put(client, god, mechanic.id, "borrowing", False)
    assert "borrowing" not in _my_module_ids(client, mechanic)
    resp = client.delete(
        f"/api/admin/users/{mechanic.id}/module-prefs/borrowing",
        headers=auth_headers(god),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["override"] is None
    assert "borrowing" in _my_module_ids(client, mechanic)


def test_grant_clears_the_users_stale_off_switch(client, db, god, mechanic):
    # The user switched borrowing off for themselves; the
    # admin's grant flip is decisive — it restores the user's
    # switch too, so the module actually appears.
    resp = client.put(
        "/api/core/my-modules/borrowing",
        json={"enabled": False},
        headers=auth_headers(mechanic),
    )
    assert resp.status_code == 200, resp.text
    assert "borrowing" not in _my_module_ids(client, mechanic)
    _put(client, god, mechanic.id, "borrowing", True)
    assert "borrowing" in _my_module_ids(client, mechanic)
    pref = (
        db.query(core_models.UserModulePref)
        .filter_by(user_id=mechanic.id, module_id="borrowing")
        .one()
    )
    assert pref.enabled is True


def test_revoke_cascades_through_dependencies(client, god, mechanic):
    # truck_accounts depends on dealers: revoking the
    # dependency hides the dependent too, and the matrix names
    # the blocker so the admin knows what else to flip.
    assert "truck_accounts" in _my_module_ids(client, mechanic)
    _put(client, god, mechanic.id, "dealers", False)
    assert "dealers" not in _my_module_ids(client, mechanic)
    assert "truck_accounts" not in _my_module_ids(client, mechanic)
    prefs = _get(client, god, mechanic.id).json()
    truck = next(p for p in prefs if p["id"] == "truck_accounts")
    assert truck["effective"] is False
    assert truck["blocked_by"] == "dealers"


def test_unknown_module_404s(client, god, mechanic):
    resp = _put(client, god, mechanic.id, "no_such_module", False)
    assert resp.status_code == 404, resp.text


def test_god_account_switches_are_its_own(client, god, second_operator):
    resp = _put(client, second_operator, god.id, "borrowing", False)
    assert resp.status_code == 403, resp.text
    resp = _put(client, god, god.id, "borrowing", False)
    assert resp.status_code == 200, resp.text
