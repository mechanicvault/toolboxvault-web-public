"""The Firecrawl recon index (sheet row 319, 2026-11-23).

Ryan's words: "yes add in the firecrawl data to it" — the
follow-on to row 317. The main chat's recon pass mapped
six makers' own stores with Firecrawl (one map call per
brand, ~97k product pages); this module turns those maps
into a part-number -> maker-page index. Row 319 served it
to the TEST AI sandbox only; row 329 (owner, 2026-11-23 —
"incorporate the firecrawl information into our AI
system") promotes it to the PRODUCTION lookup chain as
its locator: library first, then this index's jump
straight to the maker's own page, then the search walk.

The index hands out DIRECTIONS, never facts: a hit says
"the maker's own page for this part lives here", and the
chain then opens that page through the same grounded
machinery as any other page — every field in the result
still comes from a page the system actually opened.

Data: recon_data/<brand>.json, one JSON object per brand
mapping a part key (uppercase, alphanumerics only — so
"48-22-2911" and "48222911" are the same key) to the
product-page URL. Built from the raw maps by
~/workspace/firecrawl-recon/build_index.py; parsing rules
per brand live there and in the recon reports. Snap-on
repair-product pages are a separate class (a possible
future tool-record feature) and are NOT in this index.
Files load lazily, once, on first use.
"""

import json
from functools import lru_cache
from pathlib import Path

from app.modules.catalog.normalize import norm_brand, norm_text

_DATA_DIR = Path(__file__).resolve().parent / "recon_data"

# The brand strings a lookup can carry (dealer names, typed
# brands) -> the index file for that maker.
_BRAND_FILES: dict[str, str] = {
    "snap on": "snapon",
    "snapon": "snapon",
    "matco": "matco",
    "matco tools": "matco",
    "mac tools": "mac",
    "cornwell": "cornwell",
    "cornwell quality tools": "cornwell",
    "dewalt": "dewalt",
    "milwaukee": "milwaukee",
    "milwaukee tool": "milwaukee",
    "milwaukee tools": "milwaukee",
}


def part_key(value: str | None) -> str:
    """The index key for a part number: uppercase,
    alphanumerics only, so separator style never decides
    a match."""
    if not value:
        return ""
    return "".join(ch for ch in str(value).upper() if ch.isalnum())


@lru_cache(maxsize=None)
def _index(stem: str) -> dict[str, str]:
    path = _DATA_DIR / f"{stem}.json"
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): str(v) for k, v in data.items()}


def url_for(brand: str | None, model: str | None) -> str | None:
    """The maker's own product page for (brand, model), or
    None when the recon maps hold no such part.

    Row 324: a dealer pick carries the COMPANY name —
    "Snap-on Incorporated" — and the plain text match
    missed it, so the recon page was never resolved and
    TEST AI read the part as not found (207IMDFMYA,
    2026-11-23). Resolve the way the rest of the system
    does: norm_brand strips the corporate suffixes
    (Incorporated, Inc, LLC, Tools, ...); the raw spelling
    stays as the fallback for names whose middle words
    norm_brand eats ("Cornwell Quality Tools")."""
    stem = _BRAND_FILES.get(norm_brand(brand)) or _BRAND_FILES.get(
        norm_text(brand)
    )
    key = part_key(model)
    if stem is None or len(key) < 3:
        return None
    return _index(stem).get(key)
