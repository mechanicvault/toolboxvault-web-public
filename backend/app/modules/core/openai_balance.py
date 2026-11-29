"""OpenAI account balance tracking (sheet row 348, owner
2026-11-24).

OpenAI exposes NO balance API for API accounts — the prepaid
credit balance itself cannot be read by anyone. What the
Admin API does expose (with an organization Admin key) is the
real spend: GET /v1/organization/costs returns daily USD
buckets. So the site tracks the balance the only honest way
there is:

  remaining = (balance the owner entered at his last top-up)
              − (OpenAI's own spend total since that date)

The owner pastes the Admin key into Admin → Settings ONCE; it
is stored Fernet-encrypted (cloud_crypto, the Drive-token
precedent), never returned by any API — views carry only
"set / not set". The balance figure + as-of date and the
warn/critical thresholds are plain settings beside it.

Consumers:
  * the System Health widget's AI lookups line (admin_panel),
  * the operator's header bulb (GET /admin/openai-balance).

The spend answer is cached for 30 minutes in a setting so a
page load never means an OpenAI call. Separately, the AI
transport stamps QUOTA_ERROR_KEY the moment OpenAI answers
insufficient_quota (the 2026-11-21 outage shape: HTTP 429
with that code means the account is OUT of credits, not rate
limited) — a stamp newer than the last top-up reads as
out-of-credits immediately, whatever the arithmetic says.
"""

from __future__ import annotations

import time
from datetime import date, datetime, time as dtime, timezone

import httpx
from sqlalchemy.orm import Session

from app.modules.billing import entitlements
from app.modules.core import cloud_crypto

ADMIN_KEY_ENC_KEY = "ai.openai_admin_key_enc"
BALANCE_KEY = "ai.credit_balance"  # {"amount_usd": float, "as_of": "YYYY-MM-DD"}
WARN_KEY = "ai.credit_warn_usd"
CRITICAL_KEY = "ai.credit_critical_usd"
CACHE_KEY = "ai.balance_cache"
QUOTA_ERROR_KEY = "ai.quota_error_at"  # ISO datetime string

DEFAULT_WARN_USD = 25.0
DEFAULT_CRITICAL_USD = 10.0
CACHE_TTL_SECONDS = 30 * 60
_COSTS_URL = "https://api.openai.com/v1/organization/costs"
_HTTP_TIMEOUT_SECONDS = 10.0


# ------------------------------------------------------------------
# Settings plumbing
# ------------------------------------------------------------------


def admin_key_set(db: Session) -> bool:
    return bool(entitlements.get_setting(db, ADMIN_KEY_ENC_KEY, ""))


def set_admin_key(db: Session, raw_key: str) -> None:
    """Store the Admin key encrypted. An empty value clears it."""
    raw = (raw_key or "").strip()
    if raw:
        entitlements.set_setting(db, ADMIN_KEY_ENC_KEY, cloud_crypto.encrypt_secret(raw))
    else:
        entitlements.set_setting(db, ADMIN_KEY_ENC_KEY, "")


def _admin_key(db: Session) -> str:
    token = entitlements.get_setting(db, ADMIN_KEY_ENC_KEY, "") or ""
    if not token:
        return ""
    try:
        return cloud_crypto.decrypt_secret(token)
    except ValueError:
        return ""


def balance_config(db: Session) -> dict:
    raw = entitlements.get_setting(db, BALANCE_KEY, {}) or {}
    amount = raw.get("amount_usd") if isinstance(raw, dict) else None
    as_of = raw.get("as_of") if isinstance(raw, dict) else None
    return {
        "amount_usd": float(amount) if isinstance(amount, (int, float)) else None,
        "as_of": as_of if isinstance(as_of, str) and as_of else None,
    }


def set_balance_config(db: Session, amount_usd, as_of) -> None:
    entitlements.set_setting(
        db, BALANCE_KEY, {"amount_usd": amount_usd, "as_of": as_of}
    )


def thresholds(db: Session) -> tuple[float, float]:
    warn = entitlements.get_setting(db, WARN_KEY, DEFAULT_WARN_USD)
    crit = entitlements.get_setting(db, CRITICAL_KEY, DEFAULT_CRITICAL_USD)
    warn = float(warn) if isinstance(warn, (int, float)) else DEFAULT_WARN_USD
    crit = float(crit) if isinstance(crit, (int, float)) else DEFAULT_CRITICAL_USD
    return warn, crit


def note_quota_error(db: Session) -> None:
    """Stamp the moment OpenAI answered insufficient_quota."""
    entitlements.set_setting(
        db, QUOTA_ERROR_KEY, datetime.now(timezone.utc).isoformat()
    )


def _quota_error_at(db: Session) -> datetime | None:
    raw = entitlements.get_setting(db, QUOTA_ERROR_KEY, "") or ""
    if not isinstance(raw, str) or not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


# ------------------------------------------------------------------
# The spend pull + the computed answer
# ------------------------------------------------------------------


def fetch_spend_usd(admin_key: str, start_epoch: int, end_epoch: int) -> float:
    """Total USD spend in [start, end) from the Costs API.

    Daily buckets, paged. Raises on any transport/API failure —
    the caller decides what a failure means (serve the cache).
    """
    total = 0.0
    page = None
    headers = {"Authorization": f"Bearer {admin_key}"}
    for _ in range(12):  # a year of daily buckets, hard-capped
        params = {
            "start_time": start_epoch,
            "end_time": end_epoch,
            "bucket_width": "1d",
            "limit": 180,
        }
        if page:
            params["page"] = page
        response = httpx.get(
            _COSTS_URL, headers=headers, params=params,
            timeout=_HTTP_TIMEOUT_SECONDS,
        )
        if response.status_code != 200:
            raise RuntimeError(f"OpenAI Costs API returned HTTP {response.status_code}")
        body = response.json()
        for bucket in body.get("data", []):
            for result in bucket.get("results", []):
                amount = result.get("amount", {})
                if amount.get("currency", "usd") == "usd":
                    total += float(amount.get("value", 0) or 0)
        if body.get("has_more") and body.get("next_page"):
            page = body["next_page"]
        else:
            break
    return total


def _status_for(remaining: float, warn: float, crit: float) -> str:
    if remaining <= crit:
        return "check"
    if remaining <= warn:
        return "watch"
    return "ok"


def compute_balance(db: Session, *, force: bool = False, fetcher=None) -> dict:
    """The tracked balance answer.

    States: "unconfigured" (no Admin key), "no_baseline" (key
    set, no top-up figure yet), "out_of_credits" (a quota stamp
    newer than the baseline), "tracked", "stale" (the pull
    failed; serving the last good cache), "error" (the pull
    failed and there is nothing cached).
    """
    if not admin_key_set(db):
        return {"state": "unconfigured", "status": "unknown"}

    cfg = balance_config(db)
    if cfg["amount_usd"] is None or not cfg["as_of"]:
        return {"state": "no_baseline", "status": "unknown"}

    try:
        as_of_date = date.fromisoformat(cfg["as_of"])
    except ValueError:
        return {"state": "no_baseline", "status": "unknown"}
    as_of_dt = datetime.combine(as_of_date, dtime.min, tzinfo=timezone.utc)

    quota_at = _quota_error_at(db)
    out_of_credits = quota_at is not None and quota_at >= as_of_dt

    cache = entitlements.get_setting(db, CACHE_KEY, {}) or {}
    now = time.time()
    cache_fresh = (
        isinstance(cache, dict)
        and cache.get("as_of") == cfg["as_of"]
        and isinstance(cache.get("computed_epoch"), (int, float))
        and now - float(cache["computed_epoch"]) < CACHE_TTL_SECONDS
    )
    if cache_fresh and not force:
        answer = dict(cache["answer"])
    else:
        fetch = fetcher or fetch_spend_usd
        try:
            spent = fetch(
                _admin_key(db),
                int(as_of_dt.timestamp()),
                int(now) + 1,
            )
        except Exception:
            if isinstance(cache, dict) and cache.get("answer"):
                stale = dict(cache["answer"])
                stale["state"] = "out_of_credits" if out_of_credits else "stale"
                stale["status"] = "check" if out_of_credits else stale["status"]
                return stale
            return {
                "state": "out_of_credits" if out_of_credits else "error",
                "status": "check" if out_of_credits else "unknown",
                "as_of": cfg["as_of"],
            }
        remaining = cfg["amount_usd"] - spent
        warn, crit = thresholds(db)
        answer = {
            "state": "tracked",
            "status": _status_for(remaining, warn, crit),
            "remaining_usd": round(remaining, 2),
            "spent_usd": round(spent, 2),
            "balance_usd": cfg["amount_usd"],
            "as_of": cfg["as_of"],
        }
        entitlements.set_setting(db, CACHE_KEY, {
            "as_of": cfg["as_of"],
            "computed_epoch": now,
            "computed_at": datetime.now(timezone.utc).isoformat(),
            "answer": answer,
        })

    if out_of_credits:
        answer["state"] = "out_of_credits"
        answer["status"] = "check"
    return answer
