"""Row 370 (Ryan, 2026-11-25): the free tier is 50 items,
and a set counts as ONE item no matter how many pieces it
has — all its pieces enterable in full.

Pins:
- the no-plan-row fallback limit is 50 (the catalog row
  itself is moved 20 -> 50 by migration 0123);
- asset_count for a set with 13 SetPiece rows is 1;
- a standalone tool attached into a set stops counting
  while attached (the set still counts once);
- a free user at 49 items + one 13-piece set sits AT the
  limit (50), not over it.
"""

import uuid
from datetime import datetime, timezone

import pytest

from app.modules.billing import entitlements, models as billing_models
from app.modules.core import models as core_models
from app.modules.inventory import models as inventory_models

NOW = datetime.now(timezone.utc)
MECHANIC = "mechanic_technician"


@pytest.fixture()
def free_plan(db):
    plan = billing_models.Plan(
        plan_key="free", name="Free", item_limit=50,
        ai_monthly_credits=0, is_paid=False, sort_order=0,
    )
    db.add(plan)
    db.commit()
    return plan


def _make_user(db, email):
    user = core_models.User(
        id=uuid.uuid4(),
        account_number=f"TV-X-{uuid.uuid4().hex[:6]}",
        email=email,
        name="Tier User",
        password_hash="not-a-real-hash",
        account_types=[MECHANIC],
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _make_tool(db, owner_id, name, **kw):
    tool = inventory_models.Tool(
        id=uuid.uuid4(), owner_id=owner_id, name=name, created_at=NOW, **kw
    )
    db.add(tool)
    db.commit()
    return tool


def _make_set_with_pieces(db, owner_id, pieces=13):
    tool_set = _make_tool(db, owner_id, "13-piece set", is_set=True)
    for i in range(pieces):
        db.add(
            inventory_models.SetPiece(
                id=uuid.uuid4(), set_id=tool_set.id, owner_id=owner_id,
                name=f"Piece {i + 1:02d}",
            )
        )
    db.commit()
    return tool_set


def test_fallback_limit_is_50_without_a_plan_row(db):
    user = _make_user(db, "fallback50@test.dev")
    ent = entitlements.resolve_entitlement(db, user.id)
    assert ent.plan_key == "free"
    assert ent.item_limit == 50


def test_set_with_13_pieces_counts_as_one(db, free_plan):
    user = _make_user(db, "set50@test.dev")
    _make_set_with_pieces(db, user.id, pieces=13)
    assert entitlements.asset_count(db, user.id) == 1


def test_attached_tool_stops_counting_the_set_still_counts_once(db, free_plan):
    user = _make_user(db, "attach50@test.dev")
    tool_set = _make_set_with_pieces(db, user.id, pieces=13)
    loose = _make_tool(db, user.id, "Loose wrench")
    assert entitlements.asset_count(db, user.id) == 2
    loose.attached_to_set_id = tool_set.id
    db.commit()
    assert entitlements.asset_count(db, user.id) == 1


def test_free_user_at_49_plus_a_full_set_is_at_not_over(db, free_plan):
    user = _make_user(db, "edge50@test.dev")
    for i in range(49):
        _make_tool(db, user.id, f"Tool {i:02d}")
    _make_set_with_pieces(db, user.id, pieces=13)
    assert entitlements.asset_count(db, user.id) == 50
    ent = entitlements.resolve_entitlement(db, user.id)
    assert ent.item_limit == 50
