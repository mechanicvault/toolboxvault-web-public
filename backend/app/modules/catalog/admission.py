"""Library admission (sheet row 325, Ryan 2026-11-23).

Ryan's words: "our library of tools needs to be solid, not
full of shit. The only way a tool gets listed in that library
where users can pull from is if the tool was scraped from the
actual tools distributors website or catalog of some sort, or
if more than 5 people have all agreed on accepting a 3rd
party's information about it. I dont want a user typing in
some part number that some other asshole accepted the results
of a pawn shops bad descriptions, pricing, and data to accept
it to their tool inventory too. Only verified tools get put
in the library."

Two paths in, and only two:

1. Source — the data was scraped from the manufacturer's /
   dealer's / distributor's own website or catalog. Seed
   imports (printed catalogs) and verified passes carry that
   standing by construction; a web pull carries it when the
   page it opened sits on a known maker domain.
2. Consensus — more than five users have accepted the SAME
   third-party information for a part (an acceptance = a
   user saving a tool whose data came from that third-party
   lookup result). Until then a third-party find is parked:
   stored, but never served as a library answer, so one
   user's pawn-shop pull can never become the next user's
   instant answer.

Acceptances mirror the bad-match flags (rows 303/304): one
row per (user, product, data fingerprint) — a user counts
once per exact data set, and the fingerprint covers the
fields and piece list, so two different third-party listings
for the same part never merge into one consensus.
"""

import hashlib
import uuid
from urllib.parse import urlparse

from sqlalchemy import func as sa_func
from sqlalchemy.orm import Session

from app.modules.catalog import models as catalog_models
from app.modules.catalog.badmatch import result_key
from app.modules.catalog.normalize import norm_brand, norm_model

# Distinct users who must accept the same third-party data
# before it is admitted — Ryan: "more than 5 people".
CONSENSUS_THRESHOLD = 5

# Source kinds that are manufacturer/distributor data by
# construction: the printed-catalog seed, a verified pass
# (the referee, an admin, a hand verification), and a record
# admitted by consensus (its standing was earned, and a later
# write of that kind never un-admits it).
_ADMITTED_KINDS = {"seed", "verified", "consensus"}

# Known maker domains: the brands whose own sites/catalogs
# the system actually reads (the recon index brands), matched
# on the host or any subdomain of them.
MAKER_DOMAINS = (
    "snapon.com",
    "matcotools.com",
    "mactools.com",
    "cornwelltools.com",
    "dewalt.com",
    "milwaukeetool.com",
)


def _host(source_url: str | None) -> str:
    if not source_url:
        return ""
    return (urlparse(source_url).hostname or "").lower()


def _host_is_maker(source_url: str | None) -> bool:
    host = _host(source_url)
    if not host:
        return False
    return any(
        host == domain or host.endswith("." + domain)
        for domain in MAKER_DOMAINS
    )


def is_maker_source(
    *, source_url: str | None, source_kind: str | None
) -> bool:
    """True when a find's source is the manufacturer's /
    dealer's / distributor's own website or catalog — path 1
    of Ryan's admission rule."""
    if (source_kind or "") in _ADMITTED_KINDS:
        return True
    return _host_is_maker(source_url)


def is_manufacturer_provenance(
    source_url: str | None, source_kind: str | None
) -> bool:
    """Row 326: is this information FROM the dealer /
    manufacturer? Provenance, not admission — a narrower
    question than is_maker_source. True only when the data
    came off the maker's own site (domain above) or out of
    the printed-catalog seed / a verified catalog import.
    Consensus data was accepted by users but still came from
    a third-party page, so it is NOT manufacturer provenance;
    neither is an admin-verified record whose source page is
    a third-party listing."""
    if source_kind in ("seed", "verified"):
        return True
    return _host_is_maker(source_url)


def acceptance_key(result: dict) -> str:
    """The fingerprint of one accepted data set: the result's
    identity (badmatch's result key) plus a hash of the facts
    themselves — name, price and the piece list — so "the
    same information" means the same information, not just
    the same part number arriving from a different listing."""
    fields = result.get("fields") or {}
    pieces = sorted(
        norm_model(str(piece.get("model") or ""))
        for piece in (result.get("pieces") or [])
        if piece.get("model")
    )
    facts = "|".join(
        [
            str(fields.get("name") or "").strip().lower(),
            str(fields.get("msrp") or ""),
            str(result.get("piece_count") or ""),
            ",".join(pieces),
        ]
    )
    digest = hashlib.sha1(facts.encode("utf-8")).hexdigest()[:16]
    identity = result_key(
        fields.get("brand"), fields.get("model"), fields.get("name")
    )
    return f"{identity}#{digest}"


def acceptance_from_job(
    db: Session, user_id: uuid.UUID, job_id: uuid.UUID
) -> dict:
    """The save hook: a user saved a tool whose details came
    from a lookup job's result. Jobs are shared catalog data
    (any user may join a job), so the acceptance credits THIS
    user with accepting THAT job's stored result — the exact
    data the server showed, not whatever the client claims.
    A maker-sourced result needs no consensus: it is admitted
    by source already, and nothing is logged."""
    empty = {"logged": False, "users": 0, "admitted": False}
    try:
        job = db.get(catalog_models.CatalogLookupJob, job_id)
    except Exception:  # noqa: BLE001 — bookkeeping
        return empty
    if job is None or not isinstance(job.result, dict):
        return empty
    result = job.result
    if is_maker_source(
        source_url=result.get("source_url"), source_kind=None
    ):
        return {"logged": False, "users": 0, "admitted": True}
    fields = result.get("fields") or {}
    return record_acceptance(
        db,
        user_id,
        brand=str(fields.get("brand") or job.brand or ""),
        model=str(fields.get("model") or job.model or ""),
        result=result,
    )


def acceptance_count(
    db: Session, brand_key: str, model_key: str, key: str
) -> int:
    """How many distinct users have accepted this exact
    third-party data set for this part."""
    if not brand_key or not model_key or not key:
        return 0
    count = (
        db.query(
            sa_func.count(
                sa_func.distinct(catalog_models.CatalogAcceptance.user_id)
            )
        )
        .filter(
            catalog_models.CatalogAcceptance.brand_key == brand_key,
            catalog_models.CatalogAcceptance.model_key == model_key,
            catalog_models.CatalogAcceptance.acceptance_key == key,
        )
        .scalar()
    )
    return int(count or 0)


def record_acceptance(
    db: Session,
    user_id: uuid.UUID,
    *,
    brand: str,
    model: str,
    result: dict,
) -> dict:
    """Log one user's acceptance of a lookup result's data
    (they saved the tool it filled in). Idempotent per user
    per exact data set. When the acceptance is the one that
    takes the count past five distinct users, the parked
    library record for the part is admitted: it becomes
    pullable, promoted to verified with source kind
    "consensus". Returns the data set's standing. Never
    raises into the caller — acceptance bookkeeping must not
    fail a user's save."""
    fields = result.get("fields") or {}
    brand = str(fields.get("brand") or brand or "")
    model = str(fields.get("model") or model or "")
    brand_key = norm_brand(brand)
    model_key = norm_model(model)
    key = acceptance_key(result)
    logged = False
    admitted = False
    users = 0
    try:
        if brand_key and model_key:
            existing = (
                db.query(catalog_models.CatalogAcceptance)
                .filter(
                    catalog_models.CatalogAcceptance.user_id == user_id,
                    catalog_models.CatalogAcceptance.brand_key == brand_key,
                    catalog_models.CatalogAcceptance.model_key == model_key,
                    catalog_models.CatalogAcceptance.acceptance_key == key,
                )
                .first()
            )
            if existing is None:
                db.add(
                    catalog_models.CatalogAcceptance(
                        user_id=user_id,
                        brand_key=brand_key,
                        model_key=model_key,
                        acceptance_key=key,
                        source_url=(
                            str(result.get("source_url") or "")[:1000]
                            or None
                        ),
                    )
                )
                db.commit()
                logged = True
            users = acceptance_count(db, brand_key, model_key, key)
            if users > CONSENSUS_THRESHOLD:
                # Admission certifies THE DATA the users
                # accepted — never whatever a parked record
                # happens to hold. Write the accepted result
                # in as a consensus record (admitted by kind),
                # then set its standing. A record already at
                # seed/verified standing keeps its own data:
                # the trust ladder in the upsert refuses the
                # weaker write, and it needs no admission.
                from app.modules.catalog import library

                library.record_grounded(
                    db,
                    result,
                    typed_brand=brand,
                    typed_model=model,
                    source_kind="consensus",
                )
                product = library._find(
                    db,
                    str(fields.get("brand") or brand or ""),
                    model,
                    str(fields.get("upc") or ""),
                )
                if product is not None and product.status == "candidate":
                    product.admitted = True
                    product.status = "verified"
                    product.source_kind = "consensus"
                    db.commit()
                admitted = bool(
                    product is not None and product.admitted
                )
    except Exception:  # noqa: BLE001 — bookkeeping, see docstring
        db.rollback()
    return {"logged": logged, "users": users, "admitted": admitted}
