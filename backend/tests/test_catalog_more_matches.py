"""Row 327 (owner, 2026-11-23): "Find more matches".

The quick pass run again with the matches already on screen
excluded never repeats one: the library layer skips an
excluded record, the grounded walk never re-reads an
excluded page (manufacturer first, as always), and when
nothing else exists the answer is an honest empty result.
"""
import uuid

from app.modules.catalog import grounded, library, lookup
from app.modules.core import models as core_models


def _make_user(db, n):
    user = core_models.User(
        id=uuid.uuid4(),
        account_number=f"TV-M-200{n:03d}",
        email=f"more327-{n}@example.com",
        name=f"More {n}",
        password_hash="x",
        account_types=["mechanic_technician"],
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _page(url, name, msrp=100.0):
    return {
        "fields": {
            "brand": "Snap-on",
            "model": "WIDGET1",
            "name": name,
            "category": "Wrenches",
            "msrp": msrp,
        },
        "source_name": url.split("/")[2],
        "source_url": url,
        "image_url": None,
        "ai_used": False,
        "pieces": [],
        "piece_count": None,
        "photos": [],
        "specs": {},
        "warranty_type": None,
        "warranty_months": None,
        "warranty_terms": None,
    }


PAGE_A = "https://www.snapon.com/product/WIDGET1"
PAGE_B = "https://www.ebay.com/itm/WIDGET1"


def _identity(result):
    fields = result["fields"]
    return {
        "brand": fields["brand"]["value"],
        "model": fields["model"]["value"],
        "name": fields["name"]["value"],
        "source_url": result["source_url"],
    }


def test_library_match_is_not_repeated(db):
    user = _make_user(db, 1)
    library.import_product(
        db,
        {
            "brand": "Snap-on",
            "model": "MG725A",
            "name": "1/2 in Drive Impact Wrench",
            "category": "Impact Wrench",
            "msrp": 400.0,
        },
        source_name="Snap-on catalog",
        source_kind="seed",
    )
    first = lookup.run_lookup(
        db, user.id, brand="Snap-on", model="MG725A", quick=True
    )
    assert first["fields"], "the seed record answers first"
    again = lookup.run_lookup(
        db,
        user.id,
        brand="Snap-on",
        model="MG725A",
        quick=True,
        exclude=[_identity(first)],
    )
    assert again["fields"] == {}, "the shown match never repeats"


def test_walk_moves_to_the_next_page(db, monkeypatch):
    user = _make_user(db, 2)
    pages = {PAGE_A: _page(PAGE_A, "Widget from Snap-on"),
             PAGE_B: _page(PAGE_B, "Widget from eBay", msrp=90.0)}

    def fake_grounded(db_, *, brand="", model="", link="",
                      quick=False, exclude_urls=frozenset()):
        for url in (PAGE_A, PAGE_B):
            if url not in exclude_urls:
                return pages[url]
        return None

    monkeypatch.setattr(grounded, "search_configured", lambda db_: True)
    monkeypatch.setattr(grounded, "grounded_product", fake_grounded)

    first = lookup.run_lookup(
        db, user.id, brand="Snap-on", model="WIDGET1", quick=True
    )
    assert first["source_url"] == PAGE_A
    second = lookup.run_lookup(
        db,
        user.id,
        brand="Snap-on",
        model="WIDGET1",
        quick=True,
        exclude=[_identity(first)],
    )
    assert second["fields"], "a further match exists"
    assert second["source_url"] == PAGE_B
    assert second["from_manufacturer"] is False  # row 326 rides along
    third = lookup.run_lookup(
        db,
        user.id,
        brand="Snap-on",
        model="WIDGET1",
        quick=True,
        exclude=[_identity(first), _identity(second)],
    )
    assert third["fields"] == {}, "no third match — honest empty"


def test_set_membership_answer_does_not_repeat_the_standalone(db):
    # A piece with its own record AND a place in a trusted
    # set: the standalone card already presents the piece's
    # facts AND its set marker, so the set-membership
    # answer underneath it is the same match — "Find more
    # matches" must not present it as a second option.
    user = _make_user(db, 4)
    library.import_product(
        db,
        {
            "brand": "Mac Tools",
            "model": "SMUPM96TR",
            "name": "96 pc Universal Maintenance Set",
            "category": "Tool Sets",
            "msrp": 900.0,
            "pieces": [
                {"name": "Universal Impact Socket", "model": "MUP69MMR",
                 "msrp": 53.99},
            ],
            "piece_count": 1,
        },
        source_name="Mac Tools feed",
        source_kind="verified",
    )
    library.import_product(
        db,
        {
            "brand": "Mac Tools",
            "model": "MUP69MMR",
            "name": "Universal Impact Socket",
            "category": "Sockets",
            "msrp": 53.99,
        },
        source_name="Mac Tools feed",
        source_kind="verified",
    )
    first = lookup.run_lookup(
        db, user.id, brand="Mac Tools", model="MUP69MMR", quick=True
    )
    assert first["fields"]
    # The standalone card itself carries the set marker.
    assert (first.get("member_of") or {}).get("model") == "SMUPM96TR"
    second = lookup.run_lookup(
        db,
        user.id,
        brand="Mac Tools",
        model="MUP69MMR",
        quick=True,
        exclude=[_identity(first)],
    )
    assert second["fields"] == {}, "the same facts never present twice"


def test_grounded_link_mode_honors_exclusions(db, monkeypatch):
    def _boom(*args, **kwargs):
        raise AssertionError("an excluded page is never fetched")

    monkeypatch.setattr(grounded, "fetch_product_page", _boom)
    out = grounded.grounded_product(
        db,
        brand="Snap-on",
        model="WIDGET1",
        link=PAGE_A,
        exclude_urls=frozenset({PAGE_A}),
    )
    assert out is None


def test_more_route_round_trip(client, db):
    from tests.conftest import auth_headers

    user = _make_user(db, 3)
    library.import_product(
        db,
        {
            "brand": "Snap-on",
            "model": "MG725A",
            "name": "1/2 in Drive Impact Wrench",
            "category": "Impact Wrench",
            "msrp": 400.0,
        },
        source_name="Snap-on catalog",
        source_kind="seed",
    )
    resp = client.post(
        "/api/catalog/lookup/more",
        json={"brand": "Snap-on", "model": "MG725A", "exclude": []},
        headers=auth_headers(user),
    )
    body = resp.json()
    assert body["fields"], body
    assert body["from_manufacturer"] is True
    resp = client.post(
        "/api/catalog/lookup/more",
        json={
            "brand": "Snap-on",
            "model": "MG725A",
            "exclude": [
                {
                    "brand": "Snap-on",
                    "model": "MG725A",
                    "name": "1/2 in Drive Impact Wrench",
                    "source_url": None,
                }
            ],
        },
        headers=auth_headers(user),
    )
    assert resp.json()["fields"] == {}
