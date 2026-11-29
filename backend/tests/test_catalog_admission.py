"""Row 325 — library admission (Ryan, 2026-11-23).

Ryan's words: "The only way a tool gets listed in that
library where users can pull from is if the tool was scraped
from the actual tools distributors website or catalog of
some sort, or if more than 5 people have all agreed on
accepting a 3rd party's information about it. Only verified
tools get put in the library."

Pins:
  - source classification: maker domains (and subdomains)
    and seed/verified kinds admit; resale and other
    third-party pages do not;
  - a third-party find is recorded parked: stored, but
    library_result never serves it and its set never speaks
    through sets_containing;
  - a maker-sourced find is served as before;
  - admission only moves in — a later third-party write
    never un-admits, a later maker write admits;
  - acceptances count once per user per exact data set;
    five distinct users are NOT enough ("more than 5");
    the sixth admits the parked record as verified;
  - a different data set for the same part (another
    listing, another price) builds its own consensus and
    never borrows the first set's;
  - the job hook logs an acceptance for a third-party job
    result and ignores a maker-sourced one.
"""

import uuid

from app.modules.catalog import admission, library
from app.modules.catalog import models as catalog_models
from app.modules.core import models as core_models


def _make_user(db, n: int) -> core_models.User:
    user = core_models.User(
        id=uuid.uuid4(),
        account_number=f"TV-M-100{n:03d}",
        email=f"acceptor{n}@example.com",
        name=f"Acceptor {n}",
        password_hash="not-a-real-hash",
        account_types=["mechanic_technician"],
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _grounded(source_url, msrp=149.99):
    return {
        "fields": {
            "name": "Snap-on Tools 210RAFSMA 10pc Ratchet/Socket Set",
            "brand": "Snap-on",
            "model": "210RAFSMA",
            "category": "Ratchet/Socket Set",
            "msrp": msrp,
        },
        "pieces": [],
        "piece_count": None,
        "photos": [],
        "specs": {},
        "warranty_type": None,
        "warranty_months": None,
        "warranty_terms": None,
        "image_url": None,
        "source_name": source_url,
        "source_url": source_url,
    }


PAWN = "https://www.pawnamerica.com/Product/Id/426521"
MAKER = "https://shop.snapon.com/product/210RAFSMA"


def test_maker_classification():
    assert admission.is_maker_source(source_url=MAKER, source_kind="web")
    assert admission.is_maker_source(
        source_url="https://www.matcotools.com/catalog/product/x",
        source_kind="web",
    )
    assert admission.is_maker_source(
        source_url="https://webcat.cornwelltools.com/x",
        source_kind="web",
    )
    assert admission.is_maker_source(source_url=None, source_kind="seed")
    assert admission.is_maker_source(
        source_url="https://example.com/x", source_kind="verified"
    )
    assert not admission.is_maker_source(
        source_url=PAWN, source_kind="web"
    )
    assert not admission.is_maker_source(
        source_url="https://www.ebay.com/itm/123", source_kind="web"
    )
    assert not admission.is_maker_source(
        source_url="https://fakesnapon.com/product/x", source_kind="web"
    )
    assert not admission.is_maker_source(source_url=None, source_kind="web")


def test_third_party_find_is_parked_not_served(db):
    assert library.record_grounded(db, _grounded(PAWN))
    product = (
        db.query(catalog_models.CatalogProduct)
        .filter(catalog_models.CatalogProduct.model == "210RAFSMA")
        .one()
    )
    assert product.admitted is False
    assert (
        library.library_result(db, brand="Snap-on", model="210RAFSMA")
        is None
    )


def test_maker_find_is_served(db):
    assert library.record_grounded(db, _grounded(MAKER, msrp=360.0))
    result = library.library_result(db, brand="Snap-on", model="210RAFSMA")
    assert result is not None
    assert result["fields"]["msrp"] == 360.0
    assert result["admitted"] is True


def test_admission_only_moves_in(db):
    library.record_grounded(db, _grounded(PAWN))
    library.record_grounded(db, _grounded(MAKER, msrp=360.0))
    product = (
        db.query(catalog_models.CatalogProduct)
        .filter(catalog_models.CatalogProduct.model == "210RAFSMA")
        .one()
    )
    assert product.admitted is True
    # A later third-party pull must not un-admit it.
    library.record_grounded(db, _grounded(PAWN))
    db.refresh(product)
    assert product.admitted is True


def test_consensus_admits_after_more_than_five_users(db):
    library.record_grounded(db, _grounded(PAWN))
    result = _grounded(PAWN)
    users = [_make_user(db, n) for n in range(7)]
    for user in users[:5]:
        standing = admission.record_acceptance(
            db, user.id, brand="Snap-on", model="210RAFSMA", result=result
        )
    assert standing["users"] == 5
    assert standing["admitted"] is False
    assert (
        library.library_result(db, brand="Snap-on", model="210RAFSMA")
        is None
    )
    # The same user again adds nothing.
    standing = admission.record_acceptance(
        db, users[0].id, brand="Snap-on", model="210RAFSMA", result=result
    )
    assert standing["users"] == 5
    # The sixth distinct user admits it.
    standing = admission.record_acceptance(
        db, users[5].id, brand="Snap-on", model="210RAFSMA", result=result
    )
    assert standing["users"] == 6
    assert standing["admitted"] is True
    served = library.library_result(db, brand="Snap-on", model="210RAFSMA")
    assert served is not None
    product = (
        db.query(catalog_models.CatalogProduct)
        .filter(catalog_models.CatalogProduct.model == "210RAFSMA")
        .one()
    )
    assert product.status == "verified"
    assert product.source_kind == "consensus"


def test_different_data_set_builds_its_own_consensus(db):
    library.record_grounded(db, _grounded(PAWN))
    cheap = _grounded(PAWN, msrp=99.99)
    users = [_make_user(db, n) for n in range(6)]
    for user in users:
        admission.record_acceptance(
            db, user.id, brand="Snap-on", model="210RAFSMA", result=cheap
        )
    # Six users accepted the $99.99 data set. The record that
    # gets admitted holds THAT data — the $99.99 set they
    # agreed on — never the $149.99 set nobody accepted; and
    # the $149.99 set's own acceptance count is still zero.
    assert (
        admission.acceptance_count(
            db,
            "snapon",
            "210rafsma",
            admission.acceptance_key(_grounded(PAWN)),
        )
        == 0
    )
    served = library.library_result(db, brand="Snap-on", model="210RAFSMA")
    assert served is not None
    assert served["fields"]["msrp"] == 99.99


def test_acceptance_from_job(db):
    user = _make_user(db, 42)
    job = catalog_models.CatalogLookupJob(
        brand_key="snapon",
        model_key="210rafsma",
        brand="Snap-on",
        model="210RAFSMA",
        requested_by=user.id,
        status="done",
        result=_grounded(PAWN),
    )
    db.add(job)
    db.commit()
    standing = admission.acceptance_from_job(db, user.id, job.id)
    assert standing["logged"] is True
    assert standing["users"] == 1

    maker_job = catalog_models.CatalogLookupJob(
        brand_key="snapon",
        model_key="210rafsma",
        brand="Snap-on",
        model="210RAFSMA",
        requested_by=user.id,
        status="done",
        result=_grounded(MAKER, msrp=360.0),
    )
    db.add(maker_job)
    db.commit()
    standing = admission.acceptance_from_job(db, user.id, maker_job.id)
    assert standing["logged"] is False
    assert standing["admitted"] is True


def test_manufacturer_provenance_classification():
    # Row 326: provenance is narrower than admission.
    assert admission.is_manufacturer_provenance(MAKER, "web")
    assert admission.is_manufacturer_provenance(None, "seed")
    assert admission.is_manufacturer_provenance(None, "verified")
    # Consensus data was accepted, but it still came from a
    # third-party page — not manufacturer provenance.
    assert not admission.is_manufacturer_provenance(PAWN, "consensus")
    assert not admission.is_manufacturer_provenance(PAWN, "web")
    assert not admission.is_manufacturer_provenance(None, "web")
    assert not admission.is_manufacturer_provenance(None, None)


def test_shape_carries_provenance(db):
    library.record_grounded(db, _grounded(MAKER, msrp=360.0))
    result = library.library_result(db, brand="Snap-on", model="210RAFSMA")
    assert result["from_manufacturer"] is True
    # A consensus-admitted record is served (row 325) but
    # still warns (row 326): its data is not the maker's.
    library.record_grounded(db, _grounded(PAWN))
    users = [_make_user(db, 100 + n) for n in range(6)]
    for user in users:
        admission.record_acceptance(
            db, user.id, brand="Snap-on", model="210RAFSMA",
            result=_grounded(PAWN),
        )
    served = library.library_result(db, brand="Snap-on", model="210RAFSMA")
    assert served is not None
    assert served["from_manufacturer"] is False


def test_run_lookup_stamps_provenance(db):
    from app.modules.catalog import lookup

    user = _make_user(db, 200)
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
    result = lookup.run_lookup(
        db, user.id, brand="Snap-on", model="MG725A", quick=True
    )
    assert result["fields"], "the seed record should answer"
    assert result["from_manufacturer"] is True


def test_lookup_response_carries_the_provenance_stamp(client, db):
    # Row 326: the stamp must survive the API's response
    # model — a field run_lookup computes but LookupResponse
    # doesn't declare never reaches the card.
    from tests.conftest import auth_headers

    user = _make_user(db, 300)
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
    resp = client.get(
        "/api/catalog/lookup",
        params={"brand": "Snap-on", "model": "MG725A", "depth": "quick"},
        headers=auth_headers(user),
    )
    body = resp.json()
    assert body["fields"], body
    assert body["from_manufacturer"] is True


def test_parked_set_never_speaks(db):
    record = _grounded(PAWN)
    record["fields"] = dict(record["fields"], model="SET325")
    record["pieces"] = [
        {"name": "Piece One", "model": "PC325", "msrp": 10.0,
         "image_url": None}
    ]
    record["piece_count"] = 1
    library.record_grounded(db, record)
    assert library.sets_containing(db, "PC325") == []
