"""The Firecrawl recon index in the production lookup.

Row 319 built the index for the TEST AI sandbox; row 329
(owner, 2026-11-23) promoted it to the production chain as
its locator, and row 330 removed the sandbox. These tests
pin the index's production behavior:

- a part number resolves straight to the maker's own page
  (separator style and dealer company names included);
- the production chain consults the index on every lookup
  and reads the resolved page before searching;
- a quick pass whose plain read of that page comes back
  empty reads the one known maker page rendered before
  falling through to the search walk (row 321);
- a find on the maker's page is recorded to the library;
- set membership marks from the library as production
  always has.
"""

import uuid

import pytest

from app.modules.billing import ai_service
from app.modules.catalog import agent, grounded, library, lookup, recon
from app.modules.core import models as core_models


@pytest.fixture()
def seeker(db):
    user = core_models.User(
        id=uuid.uuid4(),
        account_number="TV-M-000330",
        email="recon@example.com",
        name="Recon",
        password_hash="not-a-real-hash",
        account_types=["mechanic_technician"],
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_recon_index_resolves_known_parts():
    url = recon.url_for("Snap-on", "HBBD32")
    assert url is not None
    assert "shop.snapon.com" in url and url.endswith("/HBBD32")
    # Separator style never decides a match.
    assert recon.url_for("Milwaukee", "48-22-2911") == recon.url_for(
        "Milwaukee", "48222911"
    )
    assert recon.url_for("Milwaukee", "48-22-2911") is not None
    assert recon.url_for("Mac Tools", "SMUPM96TR") is not None
    assert recon.url_for("Cornwell Quality Tools", "ZZVB3TCS") is not None
    assert recon.url_for("DeWalt", "DCN662D1") is not None
    assert recon.url_for("Matco Tools", "203F") is not None
    assert recon.url_for("Snap-on", "NOSUCHPART999") is None
    assert recon.url_for("No Such Brand", "HBBD32") is None
    assert recon.url_for("Snap-on", "") is None


def test_recon_resolves_dealer_company_names():
    """Row 324: a dealer pick carries the company name —
    "Snap-on Incorporated" — and the recon index must
    resolve it to the same page as the plain brand (Ryan's
    207IMDFMYA TEST AI miss, 2026-11-23)."""
    assert recon.url_for("Snap-on Incorporated", "207IMDFMYA") == recon.url_for(
        "Snap-on", "207IMDFMYA"
    )
    assert recon.url_for("Snap-on Incorporated", "207IMDFMYA") is not None
    assert recon.url_for("Snap-on Inc", "HBBD32") is not None
    # Names whose middle words the suffix strip eats keep
    # resolving through the raw spelling.
    assert recon.url_for("Cornwell Quality Tools", "ZZVB3TCS") is not None
    assert recon.url_for("Mac Tools", "SMUPM96TR") is not None


def test_production_consults_recon(db, seeker, monkeypatch):
    # Row 329 (owner, 2026-11-23): the recon index is the
    # production chain's locator, consulted on every lookup.
    calls = []
    monkeypatch.setattr(
        recon, "url_for", lambda *a, **k: calls.append((a, k)) or None
    )
    monkeypatch.setattr(grounded, "search_configured", lambda db: True)
    monkeypatch.setattr(
        grounded, "grounded_product", lambda db, **k: None
    )
    monkeypatch.setattr(agent, "agent_enabled", lambda db: False)
    lookup.run_lookup(db, seeker.id, brand="Snap-on", model="HBBD32", quick=True)
    assert len(calls) == 1


def test_production_walk_reads_recon_page_first(db, seeker, monkeypatch):
    calls = []

    def fake_grounded(db_, **kwargs):
        calls.append(kwargs)
        if kwargs.get("link"):
            return {
                "fields": {
                    "name": "32 oz Ball Peen Dead Blow Hammer",
                    "brand": "Snap-on",
                    "model": "HBBD32",
                },
                "source_name": "shop.snapon.com",
                "source_url": kwargs["link"],
                "image_url": None,
                "ai_used": False,
            }
        return None

    monkeypatch.setattr(grounded, "grounded_product", fake_grounded)
    monkeypatch.setattr(agent, "agent_enabled", lambda db: False)
    recorded = []
    monkeypatch.setattr(
        library, "record_grounded", lambda *a, **k: recorded.append((a, k))
    )
    result = lookup.run_lookup(
        db, seeker.id, brand="Snap-on", model="HBBD32", quick=True
    )
    expected = recon.url_for("Snap-on", "HBBD32")
    assert calls[0].get("link") == expected
    assert result["fields"]["name"]["value"] == "32 oz Ball Peen Dead Blow Hammer"
    assert result["fields"]["name"]["source"] == "web"
    # Production records what it finds (the sandbox never
    # did — that lane is gone with row 330).
    assert len(recorded) == 1


def test_production_quick_retries_recon_page_rendered(db, seeker, monkeypatch):
    """Row 321: Snap-on's pages yield nothing until rendered,
    and the quick pass never renders — the plain read of the
    recon page came back empty and 214IMFMYA read as not
    found. When the plain read of the recon page is empty,
    the chain reads that one known maker page rendered
    before falling through to the search walk."""
    calls = []

    def fake_grounded(db_, **kwargs):
        calls.append(kwargs)
        if kwargs.get("link") and kwargs.get("quick"):
            # The plain read of a JS-driven maker page: the
            # page answered, but nothing usable came off it.
            return {
                "fields": {},
                "source_name": "shop.snapon.com",
                "source_url": kwargs["link"],
                "image_url": None,
                "ai_used": False,
            }
        if kwargs.get("link"):
            return {
                "fields": {
                    "name": "32 oz Ball Peen Dead Blow Hammer",
                    "brand": "Snap-on",
                    "model": "HBBD32",
                },
                "source_name": "shop.snapon.com",
                "source_url": kwargs["link"],
                "image_url": None,
                "ai_used": False,
            }
        return None

    monkeypatch.setattr(grounded, "grounded_product", fake_grounded)
    monkeypatch.setattr(agent, "agent_enabled", lambda db: False)
    result = lookup.run_lookup(
        db, seeker.id, brand="Snap-on", model="HBBD32", quick=True
    )
    expected = recon.url_for("Snap-on", "HBBD32")
    assert calls[0].get("link") == expected and calls[0].get("quick") is True
    assert calls[1].get("link") == expected and calls[1].get("quick") is False
    assert result["fields"]["name"]["value"] == "32 oz Ball Peen Dead Blow Hammer"


def test_production_walk_reads_recon_page_for_company_name(db, seeker, monkeypatch):
    """Row 324, end to end: a lookup under the dealer-pick
    company name still reads the recon page first — the
    exact seat Ryan's 207IMDFMYA miss came from."""
    calls = []

    def fake_grounded(db_, **kwargs):
        calls.append(kwargs)
        if kwargs.get("link"):
            return {
                "fields": {
                    "name": "7 pc Shallow Impact Socket Set",
                    "brand": "Snap-on",
                    "model": "207IMDFMYA",
                },
                "source_name": "shop.snapon.com",
                "source_url": kwargs["link"],
                "image_url": None,
                "ai_used": False,
            }
        return None

    monkeypatch.setattr(grounded, "grounded_product", fake_grounded)
    monkeypatch.setattr(agent, "agent_enabled", lambda db: False)
    result = lookup.run_lookup(
        db,
        seeker.id,
        brand="Snap-on Incorporated",
        model="207IMDFMYA",
        quick=True,
    )
    expected = recon.url_for("Snap-on", "207IMDFMYA")
    assert calls[0].get("link") == expected
    assert result["fields"]["name"]["value"] == "7 pc Shallow Impact Socket Set"


def test_production_marks_library_set_membership(db, seeker, monkeypatch):
    library.import_product(
        db,
        {
            "brand": "Snap-on",
            "model": "SET319",
            "name": "Probe Set",
            "pieces": [{"model": "PIECE319", "name": "Probe Piece"}],
        },
        source_kind="verified",
        source_name="test seed",
    )

    def fake_grounded(db_, **kwargs):
        return {
            "fields": {
                "name": "Probe Piece",
                "brand": "Snap-on",
                "model": "PIECE319",
            },
            "source_name": "shop.snapon.com",
            "source_url": "https://shop.snapon.com/probe",
            "image_url": None,
            "ai_used": False,
        }

    monkeypatch.setattr(grounded, "grounded_product", fake_grounded)
    monkeypatch.setattr(grounded, "search_configured", lambda db: True)
    monkeypatch.setattr(agent, "agent_enabled", lambda db: False)

    result = lookup.run_lookup(
        db, seeker.id, brand="Snap-on", model="PIECE319", quick=True
    )
    assert result["member_of"] is not None
    assert result["member_of"]["model"] == "SET319"


def test_agent_opening_carries_recon_page(db, monkeypatch):
    captured = {}

    class _Stop(Exception):
        pass

    def fake_turn(db_, **kwargs):
        captured["items"] = kwargs["input_items"]
        raise _Stop()

    monkeypatch.setattr(ai_service, "ai_configured", lambda db_: True)
    monkeypatch.setattr(ai_service, "run_agent_turn", fake_turn)
    url = recon.url_for("Snap-on", "HBBD32")
    with pytest.raises(_Stop):
        agent.run_agent_lookup(
            db, brand="Snap-on", model="HBBD32", recon_url=url
        )
    opening = captured["items"][0]["content"]
    assert "Recon page" in opening
    assert url in opening

    captured.clear()
    with pytest.raises(_Stop):
        agent.run_agent_lookup(db, brand="Snap-on", model="HBBD32")
    assert "Recon page" not in captured["items"][0]["content"]
