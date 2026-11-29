"""Bad-match flags (sheet rows 303 + 304, Ryan 2026-11-23).

Ryan's words: "The system should also log bad matches. If
more than 5 users click not a good match for the same results
of a model number they input, that result should be excluded
from being able to be shown for that particular search.
Example: if 5 people search for TOOL123, and each user gets
XYZ result showing a match, and all 5 people click the button
NOT A GOOD MATCH, then XYZ should never come up for the
searching of TOOL123 again."

The example pins the threshold: five distinct users flagging
the same (searched model number, result) pair excludes that
result for that search. A user counts once per pair — the
unique row per (user, query, result) sees to that.
"""

import uuid

from sqlalchemy import func as sa_func
from sqlalchemy.orm import Session

from app.modules.catalog import models as catalog_models
from app.modules.catalog.normalize import norm_brand, norm_model, norm_text

# Distinct users whose flags exclude a result for a search —
# Ryan's worked example: 5 people flag, the result is gone.
EXCLUSION_THRESHOLD = 5


def query_key(model: str | None) -> str:
    """The searched model number, normalized the library way."""
    return norm_model(model or "")


def result_key(
    brand: str | None, model: str | None, name: str | None
) -> str:
    """The shown result's identity: its own brand + model,
    normalized like a library key; a result with no model of
    its own keys on its normalized name instead."""
    brand_key = norm_brand(brand or "")
    model_key = norm_model(model or "")
    if brand_key or model_key:
        return f"{brand_key}|{model_key}"
    return f"name:{norm_text(name or '')}"


def flag_count(db: Session, q_key: str, r_key: str) -> int:
    """How many distinct users have flagged this pair."""
    if not q_key or not r_key:
        return 0
    count = (
        db.query(
            sa_func.count(
                sa_func.distinct(catalog_models.CatalogBadMatch.user_id)
            )
        )
        .filter(
            catalog_models.CatalogBadMatch.query_key == q_key,
            catalog_models.CatalogBadMatch.result_key == r_key,
        )
        .scalar()
    )
    return int(count or 0)


def is_excluded(
    db: Session,
    *,
    query_model: str | None,
    result_brand: str | None,
    result_model: str | None,
    result_name: str | None,
) -> bool:
    """True when this result may no longer be shown for this
    model search — five distinct users said "Not a good
    match" to exactly this pairing."""
    q_key = query_key(query_model)
    if not q_key:
        return False
    r_key = result_key(result_brand, result_model, result_name)
    return flag_count(db, q_key, r_key) >= EXCLUSION_THRESHOLD


def record_flag(
    db: Session,
    user_id: uuid.UUID,
    *,
    query_model: str | None,
    result_brand: str | None,
    result_model: str | None,
    result_name: str | None,
) -> dict:
    """Log one user's flag. Idempotent per user: a repeat
    click on the same pair adds no second count. Returns the
    pair's standing — how many distinct users have flagged it
    and whether it is now excluded for that search."""
    q_key = query_key(query_model)
    r_key = result_key(result_brand, result_model, result_name)
    logged = False
    if q_key and r_key:
        existing = (
            db.query(catalog_models.CatalogBadMatch)
            .filter(
                catalog_models.CatalogBadMatch.user_id == user_id,
                catalog_models.CatalogBadMatch.query_key == q_key,
                catalog_models.CatalogBadMatch.result_key == r_key,
            )
            .first()
        )
        if existing is None:
            db.add(
                catalog_models.CatalogBadMatch(
                    user_id=user_id,
                    query_key=q_key,
                    result_key=r_key,
                    result_brand=(result_brand or "")[:200],
                    result_model=(result_model or "")[:200],
                    result_name=result_name[:400] if result_name else None,
                )
            )
            db.commit()
            logged = True
    users = flag_count(db, q_key, r_key)
    return {
        "logged": logged,
        "users": users,
        "excluded": users >= EXCLUSION_THRESHOLD,
    }
