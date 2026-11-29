"""Rows 303 + 304 — "Not a good match" flags and exclusion.

Ryan's words: "The system should also log bad matches. If
more than 5 users click not a good match for the same results
of a model number they input, that result should be excluded
from being able to be shown for that particular search.
Example: if 5 people search for TOOL123, and each user gets
XYZ result showing a match, and all 5 people click the button
NOT A GOOD MATCH, then XYZ should never come up for the
searching of TOOL123 again."

Pins:
  - a flag is logged once per user per (search, result) pair;
  - four distinct users do NOT exclude; five do;
  - the exclusion is scoped to the pair — another result for
    the same search, and the same result under another
    search, still show;
  - run_lookup answers an honest miss for an excluded pair
    and spawns no background job to go find it again;
  - the endpoint logs the caller's flag and answers the
    pair's standing.
"""

import uuid

from app.modules.catalog import badmatch, grounded, library, lookup
from app.modules.core import models as core_models
from tests.conftest import auth_headers


def _make_user(db, n: int) -> core_models.User:
    user = core_models.User(
        id=uuid.uuid4(),
        account_number=f"TV-M-000{n:03d}",
        email=f"flagger{n}@example.com",
        name=f"Flagger {n}",
        password_hash="not-a-real-hash",
        account_types=["mechanic_technician"],
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _grounded_widget():
    return {
        "fields": {
            "name": "MYSTERY WIDGET",
            "brand": "Matco Tools",
            "model": "XYZ99",
            "category": "Widget",
            "msrp": 42.50,
        },
        "pieces": [],
        "piece_count": None,
        "photos": ["https://img.example/widget.jpg"],
        "specs": {},
        "warranty_type": None,
        "warranty_months": None,
        "warranty_terms": None,
        "source_name": "Matco Tools",
        "source_url": "https://www.matcotools.com/catalog/product/xyz99",
        "image_url": "https://img.example/widget.jpg",
        "ai_used": False,
    }


def _flag(db, user, **overrides):
    payload = {
        "query_model": "XYZ99",
        "result_brand": "Matco Tools",
        "result_model": "XYZ99",
        "result_name": "MYSTERY WIDGET",
    }
    payload.update(overrides)
    return badmatch.record_flag(db, user.id, **payload)


def test_flag_counts_once_per_user(db):
    user = _make_user(db, 601)
    first = _flag(db, user)
    assert first == {"logged": True, "users": 1, "excluded": False}
    again = _flag(db, user)
    assert again == {"logged": False, "users": 1, "excluded": False}


def test_five_distinct_users_exclude(db):
    users = [_make_user(db, 610 + i) for i in range(5)]
    for user in users[:4]:
        standing = _flag(db, user)
    assert standing["users"] == 4
    assert standing["excluded"] is False
    assert badmatch.is_excluded(
        db,
        query_model="XYZ99",
        result_brand="Matco Tools",
        result_model="XYZ99",
        result_name="MYSTERY WIDGET",
    ) is False

    standing = _flag(db, users[4])
    assert standing == {"logged": True, "users": 5, "excluded": True}
    # Case and brand-suffix differences in later searches hit
    # the same normalized pair.
    assert badmatch.is_excluded(
        db,
        query_model="xyz99",
        result_brand="Matco",
        result_model="XYZ99",
        result_name="MYSTERY WIDGET",
    ) is True


def test_exclusion_is_scoped_to_the_pair(db):
    users = [_make_user(db, 620 + i) for i in range(5)]
    for user in users:
        _flag(db, user)
    # Same result, different search: not excluded.
    assert badmatch.is_excluded(
        db,
        query_model="OTHER1",
        result_brand="Matco Tools",
        result_model="XYZ99",
        result_name="MYSTERY WIDGET",
    ) is False
    # Same search, different result: not excluded.
    assert badmatch.is_excluded(
        db,
        query_model="XYZ99",
        result_brand="Matco Tools",
        result_model="ABC12",
        result_name="ANOTHER TOOL",
    ) is False


def test_run_lookup_hides_an_excluded_result(db, monkeypatch):
    seeker = _make_user(db, 630)
    library.record_grounded(db, _grounded_widget(), source_kind="verified")

    def _boom(db_, **kwargs):  # the library answers alone
        raise AssertionError("the web walk must not run")

    monkeypatch.setattr(grounded, "grounded_product", _boom)
    monkeypatch.setattr(lookup.grounded, "search_configured", lambda db_: True)

    before = lookup.run_lookup(
        db, seeker.id, brand="Matco", model="XYZ99", quick=True
    )
    assert before["fields"]["name"]["value"] == "MYSTERY WIDGET"

    for i in range(5):
        _flag(db, _make_user(db, 640 + i))

    after = lookup.run_lookup(
        db, seeker.id, brand="Matco", model="XYZ99", quick=True
    )
    assert after["fields"] == {}
    assert after["pieces"] == []
    assert after["image_url"] is None
    assert after["member_of"] is None
    # A clean miss — no background job goes looking for it.
    assert after["status"] == "complete"
    assert after["job_id"] is None


def test_bad_match_endpoint_logs_the_callers_flag(client, db):
    user = _make_user(db, 650)
    resp = client.post(
        "/api/catalog/lookup/bad-match",
        json={
            "query_model": "XYZ99",
            "result_brand": "Matco Tools",
            "result_model": "XYZ99",
            "result_name": "MYSTERY WIDGET",
        },
        headers=auth_headers(user),
    )
    assert resp.status_code == 200
    assert resp.json() == {"logged": True, "users": 1, "excluded": False}
    # A repeat click from the same user adds no second count.
    resp = client.post(
        "/api/catalog/lookup/bad-match",
        json={
            "query_model": "XYZ99",
            "result_brand": "Matco Tools",
            "result_model": "XYZ99",
            "result_name": "MYSTERY WIDGET",
        },
        headers=auth_headers(user),
    )
    assert resp.status_code == 200
    assert resp.json() == {"logged": False, "users": 1, "excluded": False}
