"""Row 329 (owner, 2026-11-23): the Firecrawl recon index
joins the PRODUCTION lookup chain as its locator, and set
pieces become deterministic — a set result that comes
back without its contents pulls the maker's set-members
page directly, re-reading it once when a read comes back
empty (BLPXZNM389: one read of Snap-on's members page
returned all 9 pieces, the next read of the same page
returned none).
"""

import pytest

from app.modules.catalog import grounded, lookup, manuals, recon


@pytest.fixture()
def seeker(db):
    import uuid as _uuid

    from app.modules.core import models as core_models

    user = core_models.User(
        id=_uuid.uuid4(),
        account_number="TV-M-000901",
        email="index-seeker@example.com",
        password_hash="not-a-real-hash",
        name="Index Seeker",
        account_types=["mechanic"],
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _grounded_result(url, name="Maker Tool"):
    return {
        "fields": {
            "name": name,
            "brand": "Snap-on",
            "model": "BLPXZNM389",
            "msrp": 210.0,
        },
        "pieces": [],
        "piece_count": None,
        "photos": [],
        "specs": {},
        "warranty_type": None,
        "warranty_months": None,
        "warranty_terms": None,
        "image_url": None,
        "source_name": "Snap-on",
        "source_url": url,
        "ai_used": False,
    }


def test_production_lookup_jumps_the_recon_index(db, seeker, monkeypatch):
    # No search provider is configured in the test DB: before
    # row 329 the grounded section never even ran in
    # production without one. The recon hit admits it, the
    # chain reads the maker's page the index resolved, and
    # the find is recorded to the library (production
    # behavior — the sandbox never recorded).
    maker_url = "https://shop.snapon.com/product/BLPXZNM389"
    monkeypatch.setattr(
        recon, "url_for", lambda brand, model: maker_url
    )
    calls = []

    def fake_grounded(db_, *, brand="", model="", link="", quick=False,
                      exclude_urls=frozenset()):
        calls.append(link)
        if link == maker_url:
            return _grounded_result(maker_url)
        return None

    monkeypatch.setattr(grounded, "grounded_product", fake_grounded)
    result = lookup.run_lookup(
        db, seeker.id, brand="Snap-on", model="BLPXZNM389", quick=True
    )
    assert calls and calls[0] == maker_url
    assert result["fields"], "the production chain answered from the index jump"
    assert result["source_url"] == maker_url
    from app.modules.catalog import library

    recorded = library.library_result(
        db, brand="Snap-on", model="BLPXZNM389"
    )
    assert recorded is not None, "a production find is recorded to the library"


_PRODUCT_PAGE = """
<html><head>
<title>BLPXZNM389 Triple Square XZN Stubby Socket Driver Set</title>
<script type="application/ld+json">
{"@type":"Product","name":"Triple Square XZN Stubby Socket Driver Set",
 "brand":"Snap-on","model":"BLPXZNM389",
 "offers":{"price":210.00}}
</script>
</head><body><h1>BLPXZNM389</h1><p>A 9 piece set.</p></body></html>
"""

_MEMBERS_PAGE = """
<html><head>
<title>BLPXZNM389 set members</title>
<script type="application/ld+json">
{"@type":"Product","name":"Triple Square XZN Stubby Socket Driver Set",
 "brand":"Snap-on","model":"BLPXZNM389",
 "hasPart":[
   {"@type":"Product","name":"XZN Stubby Socket 8mm","sku":"BLPXZN8","offers":{"price":21.00}},
   {"@type":"Product","name":"XZN Stubby Socket 10mm","sku":"BLPXZN10","offers":{"price":22.00}},
   {"@type":"Product","name":"XZN Stubby Socket 12mm","sku":"BLPXZN12","offers":{"price":23.00}}]}
</script>
</head><body><h1>BLPXZNM389 members</h1></body></html>
"""

_MEMBERS_EMPTY_PAGE = """
<html><head>
<title>BLPXZNM389 set members</title>
<script type="application/ld+json">
{"@type":"Product","name":"Triple Square XZN Stubby Socket Driver Set",
 "brand":"Snap-on","model":"BLPXZNM389"}
</script>
</head><body><h1>BLPXZNM389 members</h1></body></html>
"""

_PRODUCT_URL = "https://shop.snapon.com/product/BLPXZNM389"
_MEMBERS_URL = "https://shop.snapon.com/product-members/members/BLPXZNM389"


def _stub_fetch(monkeypatch, pages):
    monkeypatch.setattr(
        manuals, "_host_ips", lambda host: ["93.184.216.34"]
    )
    counts = {}

    def fetch(url):
        counts[url] = counts.get(url, 0) + 1
        page = pages[url]
        if isinstance(page, list):
            return page[min(counts[url] - 1, len(page) - 1)]
        return page

    monkeypatch.setattr(grounded, "_fetch_html", fetch)
    return counts


def test_set_result_pulls_the_members_page(db, monkeypatch):
    _stub_fetch(
        monkeypatch,
        {_PRODUCT_URL: _PRODUCT_PAGE, _MEMBERS_URL: _MEMBERS_PAGE},
    )
    result = grounded.grounded_product(
        db, brand="Snap-on", model="BLPXZNM389", link=_PRODUCT_URL
    )
    assert result is not None
    assert [p["model"] for p in result["pieces"]] == [
        "BLPXZN8",
        "BLPXZN10",
        "BLPXZN12",
    ]


def test_members_page_is_reread_when_it_comes_back_empty(db, monkeypatch):
    counts = _stub_fetch(
        monkeypatch,
        {
            _PRODUCT_URL: _PRODUCT_PAGE,
            _MEMBERS_URL: [_MEMBERS_EMPTY_PAGE, _MEMBERS_PAGE],
        },
    )
    result = grounded.grounded_product(
        db, brand="Snap-on", model="BLPXZNM389", link=_PRODUCT_URL
    )
    assert result is not None
    assert len(result["pieces"]) == 3
    assert counts[_MEMBERS_URL] == 2, "an empty members read is re-read once"


def test_members_failure_leaves_the_result_standing(db, monkeypatch):
    monkeypatch.setattr(
        manuals, "_host_ips", lambda host: ["93.184.216.34"]
    )

    def fetch(url):
        if url == _MEMBERS_URL:
            raise grounded.PageFetchError("Couldn't reach that page.")
        return _PRODUCT_PAGE

    monkeypatch.setattr(grounded, "_fetch_html", fetch)
    result = grounded.grounded_product(
        db, brand="Snap-on", model="BLPXZNM389", link=_PRODUCT_URL
    )
    assert result is not None
    assert result["fields"]["name"].startswith("Triple Square")
    assert result["pieces"] == []
