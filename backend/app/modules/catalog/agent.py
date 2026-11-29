"""The catalog agent (lookup rebuild Phase 3, 2026-11-20).

Replaces the fixed fetch-and-parse walk with an evidence-
gathering loop: a driver model with a small set of
brand-agnostic tools (open a page, read one section, read or
replay a recorded data response, reload for another slice of
a rotating list, search the maker's site, open a piece's own
page, check the library, submit). The driver proposes; the
referee (referee.py, plain code) decides what is proven;
only a referee-verified result is written to the library as
verified — everything else lands as a candidate or stays a
labeled partial.

The rules the driver works under are Ryan's: the user gives
a part number, never a web address; facts come only from
pages and responses the system actually opened; retail
prices only (internal PRICE: tags are stripped at the
evidence layer before the model can see them); a labeled
partial is a correct outcome and an invented piece is a
failure.

Runs behind the operator flag `catalog.agent_enabled`
(default off) and only on the full-import path — the quick
path keeps today's behavior until Phase 4's jobs land.
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from app.modules.billing import ai_service, entitlements
from app.modules.catalog import evidence, grounded, library, recipes, referee
from app.modules.catalog.normalize import norm_model

_MAX_STEPS = 40
_MAX_STALE_SUBMITS = 3


def _clean_str(value) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return None


def _clean_num(value) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.replace("$", "").replace(",", "").strip())
        except ValueError:
            return None
    return None


def _sanitize_proposal(proposal: dict) -> dict:
    """Coerce a model-written proposal into the shapes the
    referee and the result builder rely on. Model output is
    untrusted typing: a live run proposed photos=true and
    crashed the result builder (2026-11-20). Wrong-typed
    values are dropped, never guessed at — the referee then
    judges the honest remainder."""
    if not isinstance(proposal, dict):
        return {}
    product_in = proposal.get("product")
    product_in = product_in if isinstance(product_in, dict) else {}
    product: dict = {}
    for key in ("brand", "model", "name", "category", "size", "description"):
        cleaned = _clean_str(product_in.get(key))
        if cleaned is not None:
            product[key] = cleaned
    msrp = _clean_num(product_in.get("msrp"))
    if msrp is not None:
        product["msrp"] = msrp
    photos_in = product_in.get("photos")
    product["photos"] = (
        [p for p in photos_in if isinstance(p, str)] if isinstance(photos_in, list) else []
    )
    specs_in = product_in.get("specs")
    product["specs"] = specs_in if isinstance(specs_in, dict) else {}
    for key in ("warranty_type", "warranty_terms", "source_name", "source_url"):
        cleaned = _clean_str(product_in.get(key))
        if cleaned is not None:
            product[key] = cleaned
    months = _clean_num(product_in.get("warranty_months"))
    if months is not None:
        product["warranty_months"] = int(months)
    pieces: list = []
    pieces_in = proposal.get("pieces")
    if isinstance(pieces_in, list):
        for entry in pieces_in:
            if not isinstance(entry, dict):
                continue
            piece: dict = {}
            for key in ("name", "model"):
                cleaned = _clean_str(entry.get(key))
                if cleaned is not None:
                    piece[key] = cleaned
            price = _clean_num(entry.get("msrp"))
            if price is not None:
                piece["msrp"] = price
            image = _clean_str(entry.get("image_url"))
            if image is not None:
                piece["image_url"] = image
            qty = _clean_num(entry.get("qty"))
            if qty is not None:
                piece["qty"] = int(qty)
            source = _clean_str(entry.get("source"))
            if source is not None:
                piece["source"] = source
            evidence_in = entry.get("evidence")
            if isinstance(evidence_in, list):
                cleaned_evidence = []
                for item in evidence_in:
                    if isinstance(item, dict):
                        cleaned_evidence.append(
                            {
                                "id": _clean_str(item.get("id")) or "",
                                "quote": _clean_str(item.get("quote")) or "",
                            }
                        )
                    elif isinstance(item, str):
                        cleaned_evidence.append(item)
                piece["evidence"] = cleaned_evidence
            pieces.append(piece)
    stated = _clean_num(proposal.get("stated_piece_count"))
    return {
        "product": product,
        "is_set": proposal.get("is_set") is True,
        "stated_piece_count": int(stated) if stated is not None else None,
        "makeup": proposal.get("makeup") if isinstance(proposal.get("makeup"), list) else [],
        "pieces": pieces,
        "status": proposal.get("status"),
    }

_CROSS_SELL_KEYWORDS = ("similar", "related", "recommended", "you may also", "customers also", "also bought")
_CONTENTS_KEYWORDS = ("set details", "set contents", "contents", "includes", "included", "in the box")

_DRIVER_INSTRUCTIONS = """You find the complete, verified catalog record for ONE tool part number, for a tool-inventory app used by mechanics.

RULES
1. Every fact you report must come from evidence you opened with a tool. Your own knowledge is never evidence. PIECES ARE ASSEMBLED BY THE SYSTEM from what you gather — the contents cards you collect, the data responses recorded, the piece pages you open — so your job is the gathering: collect the contents, open the missing pieces' own pages, read the data responses. List in your proposal any pieces you found; the system's assembly merges with them and the referee judges the union.
2. The part number must match exactly, including dots, dashes and suffixes (MUP65.5MMR != MUP655MMR). If no page shows it as the product's own number, submit status not_found. Never substitute a similar product.
3. Retail price only. Ignore any internal price levels, dealer, net, or tag-style prices. Leave price empty rather than guess.
4. Sets: find the stated piece count and the described makeup first. Then gather pieces until your confirmed list matches both. Prefer, in order: collect_contents on the product page — it reloads the page in code and unions the VISIBLE set-contents cards until the stated count is reached; recorded data responses that hold the list (collect_pieces unions a rotating response the same way); the site's own search for the specific missing pieces the makeup predicts. Submit a first checkpoint as soon as the product is identified — after a partial submit the system auto-collects the contents in code once, and your remaining job is only the pieces still missing after that.
5. Pieces may only come from the set-contents section (or a piece page that says it belongs to this set). Never take pieces from similar / related / recommended rails, even if prices look right. Add-on products the page advertises go in addons, never in pieces.
6. When the referee returns gaps, work only on those gaps. Stop when the referee says verified, when two submits in a row confirm nothing new, or when told to stop. A labeled partial result is a correct outcome; an invented piece is a failure.
7. Be economical: read sections, not whole pages; open pieces in parallel batches.
8. Use the manufacturer's English (US) page. A foreign-language mirror of the brand's site is not the product page for a US part number — if a page's text is in another language, leave it and keep searching. Product and piece names must be in English.
9. When the referee lists pieces as unconfirmed "no evidence", gathering those exact pieces is your next job: open each one's own page. Never submit the same proposal twice without new gathering in between — an unchanged resubmit wastes the run.
10. Snap-on (shop.snapon.com): a set's pieces live on its SET MEMBERS page, not the product page — call collect_members to read that page in code; the members list is the manufacturer's own contents list. A single piece's page carries a Sets button naming the sets it belongs to. Only the manufacturer's own domains count as evidence — foreign mirrors of the store are not the product's page.
11. A part can exist ONLY as a piece of a set — the maker sells the set, and some of its pieces have no page of their own (Mac Tools MUP65.5MMR lives only inside SMUPM96TR). When library_lookup names sets containing the part, that is a FIND, not a miss: fetch that set (read_feed or open_page on the SET's part number), take the piece's own row from the set's contents (its name, price and photo as the set's data gives them), and submit the PIECE as found (is_set false), naming the set it belongs to in the description. Never submit not_found while a set containing the part is known.
12. START AT THE MANUFACTURER (owner-directed 2026-11-21). Your first move for any part is the maker's own website: run a site-restricted web search (site:<the brand's official domain>) or use the site's own search, and open the part's page there BEFORE any retailer, marketplace, or resale / pawn listing. Third-party listings are fallbacks for when the manufacturer does not carry the part — never the first source when the maker has it. When the manufacturer's page and a third-party listing both cover the part, the manufacturer's page is the evidence; gather the listing only for a gap the maker's page leaves open."""

_TOOLS = [
    {
        "type": "web_search",
    },
    {
        "type": "function",
        "name": "open_page",
        "description": "Open a product page in a real browser. Returns a compact page map: title, stated piece count, structured products, labeled sections with card counts and samples, and the recorded data responses (ids R1, R2, ...). Sections get ids S1, S2, ...",
        "parameters": {
            "type": "object",
            "properties": {"url": {"type": "string"}},
            "required": ["url"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "read_section",
        "description": "Read one section of the last opened page in full: every card's text.",
        "parameters": {
            "type": "object",
            "properties": {"section_id": {"type": "string"}},
            "required": ["section_id"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "read_data_response",
        "description": "Read a recorded data response (by id), or the array at a path inside it.",
        "parameters": {
            "type": "object",
            "properties": {
                "response_id": {"type": "string"},
                "path": {"type": "string"},
            },
            "required": ["response_id", "path"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "replay_data_response",
        "description": "Re-request a recorded data response directly (fast, no page render) — the way to get another slice of a rotating list. Returns how many NEW part numbers it added.",
        "parameters": {
            "type": "object",
            "properties": {"response_id": {"type": "string"}},
            "required": ["response_id"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "collect_pieces",
        "description": "For a ROTATING set-contents response: replays it in code (up to 8 times, no steps spent) until the union of pieces stops growing or reaches the stated count, and returns the full unioned piece list at once. Use this instead of replaying by hand whenever a set's contents rotate.",
        "parameters": {
            "type": "object",
            "properties": {"response_id": {"type": "string"}},
            "required": ["response_id"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "collect_contents",
        "description": "THE primary way to gather a set's contents: reloads the product page in code (up to 6 times, no steps spent) and unions the VISIBLE set-contents cards across loads — a page that shows a rotating slice of its contents yields the full list this way. Returns the gathered cards. Use it on the set's product page before anything else. Pass url null to collect from the page already open.",
        "parameters": {
            "type": "object",
            "properties": {"url": {"type": ["string", "null"]}},
            "required": ["url"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "collect_members",
        "description": "For a brand whose store keeps a set's contents on a dedicated members page (Snap-on's SET MEMBERS page): loads that page in code (no steps spent) and reads the member rows the page prints — every piece with its price and photo. The members list is the manufacturer's own contents list. Use it on Snap-on sets before hunting pieces any other way.",
        "parameters": {
            "type": "object",
            "properties": {"url": {"type": ["string", "null"]}},
            "required": ["url"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "interact",
        "description": "Reload the current page (a fresh render — another slice of any rotating list) and report which cards in each section are new.",
        "parameters": {
            "type": "object",
            "properties": {"action": {"type": "string", "enum": ["reload"]}},
            "required": ["action"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "site_search",
        "description": "Search one site (the maker's own search via web search) for a part number or product.",
        "parameters": {
            "type": "object",
            "properties": {
                "site": {"type": "string"},
                "query": {"type": "string"},
            },
            "required": ["site", "query"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "open_piece",
        "description": "Open a piece's own product page (found via site_search or a card link): confirms the part number and gives its retail price, photo, brand and drive.",
        "parameters": {
            "type": "object",
            "properties": {"url": {"type": "string"}},
            "required": ["url"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "read_feed",
        "description": "Read the maker's structured data feed for this part number when one exists (Mac Tools today): retail fields and the set's piece list, returned as citable evidence. Try it before the open-page walk for supported brands.",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "library_lookup",
        "description": "What the site's own library already holds for this brand + part number (status and trust included), and which sets contain a piece.",
        "parameters": {
            "type": "object",
            "properties": {"piece_model": {"type": "string"}},
            "required": ["piece_model"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "submit",
        "description": "Hand a proposal to the referee. It answers verified, or partial with the exact gaps. Proposal: {status: found|not_found, product: {brand, model, name, category, size, msrp, description, photos, specs, warranty{type,months,terms}}, is_set, stated_piece_count, makeup: [{type, drive, size_from, size_to, qty}], pieces: [{model, name, msrp, image_url, qty, source, evidence: [{id, quote}]}], addons: [...]}",
        "parameters": {
            "type": "object",
            "properties": {"proposal": {"type": "object"}},
            "required": ["proposal"],
            "additionalProperties": False,
        },
        "strict": False,
    },
]


def agent_enabled(db: Session) -> bool:
    value = (entitlements.get_setting(db, "catalog.agent_enabled", "") or "")
    return value.strip().lower() in ("on", "true", "1", "yes")


# -- seams (stubbed in tests) -------------------------------------


def _load_page(url: str) -> tuple[str, list, list, str]:
    """(html, media, recordings, view) for one URL: the
    recorded browser render when available, the raw download
    as fallback — the same discipline as the old walk. `view`
    says which one the agent is actually looking at, so a
    degraded read is visible in the tool result instead of
    silently thinner (the 2026-11-20 smoke run: the recorded
    render had never worked and every page arrived raw)."""
    url = grounded.validate_page_url(url)
    try:
        from app.modules.catalog import rendered

        if rendered.rendered_enabled():
            html, media, recordings = rendered.render_page_recorded(url)
            return html, media, recordings, "rendered"
    except Exception:
        pass
    html = grounded._fetch_html(url)
    return html, [], [], "raw"


def _fetch_url(url: str) -> tuple[str, str]:
    """(content_type, body) for replaying a recorded data
    response directly. Safety-checked like any fetch."""
    import httpx

    url = grounded.validate_page_url(url)
    response = httpx.get(
        url,
        headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"},
        timeout=20.0,
        follow_redirects=True,
    )
    return (response.headers.get("content-type", ""), response.text)


_TITLE_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-]{2,23}$")
_DOLLAR_RE = re.compile(r"\$\s?(\d[\d,]*\.\d{2})")


_MULTI_LABEL_SUFFIXES = {"com", "co", "net", "org", "ac", "gov"}


def _reg_domain(url: str) -> str:
    """The registrable domain of a URL — the ground a page
    stands on. shop.snapon.com -> snapon.com; a mirror like
    www.snapon.com.vn -> snapon.com.vn, a DIFFERENT ground:
    the same brand name on a foreign domain is not the
    manufacturer's own store (round 29)."""
    host = (urlparse(url).hostname or "").lower()
    labels = host.split(".")
    if len(labels) <= 2:
        return host
    if labels[-2] in _MULTI_LABEL_SUFFIXES:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def _piece_page(url: str) -> dict:
    """The parsed product page for one piece (grounded's
    reader — the facts, never the AI's word).

    Round 24: some shops (Snap-on's) expose no structured
    product data at all — grounded parses the page fine
    (title, text) but finds zero candidates, and every
    piece page read as not-found (106TMUA trace, 2026-11-21).
    When the title itself carries the shop's own
    'Name | MODEL | Store' shape and the URL's last segment
    agrees, that IS the page's product statement: build the
    one candidate from the title + the first dollar price
    in the page text. Nothing is invented — every field is
    read off the rendered page the system actually opened."""
    page = grounded.fetch_product_page(url)
    if page.get("candidates"):
        return page
    title = str(page.get("title") or "")
    segments = [s.strip() for s in title.split("|") if s.strip()]
    model = None
    name = None
    if len(segments) >= 2:
        last_segment = url.rstrip("/").rsplit("/", 1)[-1]
        for segment in segments[1:]:
            if _TITLE_MODEL_RE.match(segment) and any(
                ch.isdigit() for ch in segment
            ):
                model = segment
                name = segments[0]
                break
        if model and norm_model(last_segment) not in ("", norm_model(model)):
            # The URL names a different product than the
            # title does — trust neither, stay not-found.
            if norm_model(model) not in norm_model(last_segment) and (
                norm_model(last_segment) not in norm_model(model)
            ):
                model = None
    if not model:
        return page
    price = None
    dollar = _DOLLAR_RE.search(str(page.get("text") or "")[:4000])
    if dollar:
        try:
            price = float(dollar.group(1).replace(",", ""))
        except ValueError:
            price = None
    page = dict(page)
    page["candidates"] = [
        {
            "model": model,
            "name": name,
            "msrp": price,
            "image": None,
            "brand": None,
            "size": None,
        }
    ]
    return page


# -- the run -------------------------------------------------------


_PART_NO_RE = re.compile(
    r"(?i)\bpart\s*no\.?\s*:?\s*([A-Za-z0-9][A-Za-z0-9.\-]*)"
)

_SKU_KEYS = ("modelCode", "sku", "SKU", "skuId", "model", "part_number", "partNumber", "partNo", "item_number", "itemNumber", "mfgPartNumber", "code")
_NAME_KEYS = ("displayName", "name", "title", "productName", "product_name", "longDisplayName", "description")
_PRICE_KEYS = ("price", "msrp", "retail_price", "retailPrice", "list_price", "listPrice", "amount")
_PRICE_SUBKEYS = ("minListPrice", "listPrice", "minSalePrice", "price")
_IMAGE_KEYS = ("image", "image_url", "imageUrl", "img", "thumbnail", "imageURL")
_MEDIA_KEYS = ("largeImg", "smallImg", "thumbnailImg", "image", "url")


def _first(item: dict, keys: tuple[str, ...]):
    for key in keys:
        value = item.get(key)
        if value not in (None, ""):
            return value
    return None


def _sku_of(item: dict) -> str | None:
    """The part number of one product object. Field names
    come from REAL captured payloads, not guesses — the
    first version of this reader invented a shape and read
    zero pieces from the very page the tool was built for
    (Matco's getProductsData names it modelCode, 2026-11-20).
    An ATG-style `skus` map is keyed by the part number
    itself, which is the fallback."""
    value = _first(item, _SKU_KEYS)
    if isinstance(value, str) and any(ch.isdigit() for ch in value):
        return value
    skus = item.get("skus")
    if isinstance(skus, dict):
        for key in skus:
            if isinstance(key, str) and any(ch.isdigit() for ch in key):
                return key
    return None


def _price_of(item: dict) -> float | None:
    price = _first(item, _PRICE_KEYS)
    if isinstance(price, dict):
        price = _first(price, _PRICE_SUBKEYS)
    if price is None:
        block = item.get("productPrice")
        if isinstance(block, dict):
            price = _first(block, _PRICE_SUBKEYS)
    try:
        return float(str(price).replace("$", "").replace(",", "")) if price is not None else None
    except (TypeError, ValueError):
        return None


def _image_of(item: dict, sku: str | None) -> str | None:
    image = _first(item, _IMAGE_KEYS)
    if isinstance(image, str):
        return image
    media = item.get("media")
    if not isinstance(media, dict):
        skus = item.get("skus")
        if isinstance(skus, dict) and sku and isinstance(skus.get(sku), dict):
            media = skus[sku].get("media")
    if isinstance(media, dict):
        image = _first(media, _MEDIA_KEYS)
        if isinstance(image, str):
            return image
    return None


def _extract_products(data) -> list[dict]:
    """The product rows inside a recorded JSON payload:
    the largest array of objects that carry part numbers,
    read tolerantly (each brand names its fields its own
    way). Returns [{model, name, msrp, image_url}]."""
    best: list = []

    def walk(node, depth: int = 0):
        nonlocal best
        if depth > 6:
            return
        if isinstance(node, list):
            if len(node) >= 2 and all(isinstance(x, dict) for x in node):
                with_sku = [x for x in node if _sku_of(x)]
                if len(with_sku) >= 2 and len(with_sku) > len(best):
                    best = with_sku
            for child in node:
                walk(child, depth + 1)
        elif isinstance(node, dict):
            for child in node.values():
                walk(child, depth + 1)

    walk(data)
    out = []
    for item in best:
        sku = _sku_of(item)
        out.append(
            {
                "model": str(sku),
                "name": str(_first(item, _NAME_KEYS) or ""),
                "msrp": _price_of(item),
                "image_url": _image_of(item, sku),
            }
        )
    return out


_TOKEN_RE = re.compile(r"[A-Za-z]*\d[A-Za-z0-9.\-]{2,}")


def _tokens(text: str) -> set[str]:
    return {
        norm_model(match.group(0))
        for match in _TOKEN_RE.finditer(text or "")
        if any(ch.isdigit() for ch in match.group(0))
    }


_RUN_RE = re.compile(r"\d+")


def _pattern_candidates(models) -> list[str]:
    """Model numbers implied by a family's numbering run:
    when a set's confirmed pieces include BUP10M6V, BUP11M6V
    and BUP14M6V, the run itself names BUP12M6V and BUP13M6V
    as candidates worth checking (round 14 — traced run #9
    ended with exactly those interior holes unhunted: the
    rotating contents never served them and nothing else
    named them). A family is a model shape with one digit
    run masked (BUP##M6V); the varying run is the index.
    Pure string arithmetic on observed models — no brand
    knowledge; a candidate only becomes a piece if its own
    page is really found and the referee's witnesses agree."""
    families: dict[str, dict[int, tuple[int, int, int]]] = {}
    for model in models:
        text = str(model or "")
        for match in _RUN_RE.finditer(text):
            key = text[: match.start()] + "#" + text[match.end():]
            slot = families.setdefault(key, {})
            slot[int(match.group())] = (
                len(match.group()),
                match.start(),
                match.end(),
            )
    out: list[str] = []
    for key, present in families.items():
        if len(present) < 3:
            continue
        low, high = min(present), max(present)
        if high - low > 40:
            continue
        width, start, end = present[low]
        for number in range(low, high + 1):
            if number not in present:
                out.append(key.replace("#", f"{number:0{width}d}", 1))
    return out[:8]


_FAMILY_SPLIT_RE = re.compile(r"^([A-Za-z]+)(\d+(?:\.\d+)?)(.*)$")


def _family_candidates(confirmed_pieces, corpus: str) -> list[str]:
    """Round 23: models implied by ONE confirmed sibling
    plus the manufacturer's own size list. BXP6V confirmed;
    the contents sentence names extension sizes 3, 6 and 12
    — so BXP3V and BXP12V are worth page-checking even
    though no numbering run of three ever named them
    (traced run #17 ended 22 of 24 with exactly those two
    never surfaced by any channel). Candidate generation
    only: a piece counts when its own page is really found
    and the referee's witnesses agree."""
    groups = _text_groups(corpus, "")
    if not groups:
        return []
    present: dict[tuple[str, str], set[float]] = {}
    siblings: list[tuple[dict, tuple[str, str, str, str]]] = []
    for piece in confirmed_pieces:
        model = str(piece.get("model") or "")
        match = _FAMILY_SPLIT_RE.match(model)
        if not match:
            continue
        prefix, digits, suffix = match.group(1), match.group(2), match.group(3)
        try:
            size = float(digits)
        except ValueError:
            continue
        present.setdefault((prefix.upper(), suffix.upper()), set()).add(size)
        siblings.append((piece, (prefix, digits, suffix, model)))
    out: list[str] = []
    for piece, (prefix, digits, suffix, model) in siblings:
        name = str(piece.get("name") or "").lower()
        have = present.get((prefix.upper(), suffix.upper()), set())
        for group in groups:
            if not group["keyword"] or group["keyword"] not in name:
                continue
            if group["kind"] == "range":
                sizes = [float(s) for s in range(int(group["lo"]), int(group["hi"]) + 1)]
            else:
                sizes = [float(s) for s in group["sizes"]]
            for size in sizes:
                if size in have:
                    continue
                text = str(int(size)) if float(size).is_integer() else str(size)
                if digits.startswith("0") and len(digits) > len(text):
                    text = text.zfill(len(digits))
                candidate = f"{prefix}{text}{suffix}"
                if candidate not in out:
                    out.append(candidate)
    return out[:8]


_WITNESS_RE = re.compile(r"seen only in: ([CDdPM/]+)")


def _witnesses_of(reason) -> set[str]:
    """The witness letters inside a referee unconfirmed
    reason ("no set-membership witness (seen only in: D/P)")
    as a set — the matchers that name data-only and
    page-only pieces for the next-step hints and the hunts."""
    match = _WITNESS_RE.search(str(reason or ""))
    if not match:
        return set()
    return {w for w in match.group(1).split("/") if w}


# -- Round 18: the manufacturer's own contents sentence as a
# membership witness. Traces #12/#13 plateaued at 15 of 24:
# the tail pieces were gathered (their own pages opened) but
# sat at witness P alone, because the only second witness —
# the makeup — depended on the driver transcribing the set's
# contents into structured groups, and its transcription
# kept failing to sum. The product page states the contents
# in prose ("10mm-19mm standard and deep universal sockets,
# 3", 6" and 12" impact extensions...") and the run holds
# that page's full HTML itself. The SYSTEM parses the
# sentence; the parse must account for the stated count
# (within the slack of unparseable singles like an adapter)
# before any witness is granted.

_TEXT_KEYWORDS = referee.CONTENTS_KEYWORDS
_RANGE_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:mm)?\s*(?:-|–|—|\bto\b)\s*(\d+(?:\.\d+)?)\s*mm\b",
    re.I,
)
_LIST_RE = re.compile(
    r"((?:\d+(?:\.\d+)?\s*(?:\"|″|\binch(?:es)?\b|\bin\.?\b)\s*"
    r"(?:,\s*(?:and\s+)?|&\s*|\band\s+))+\d+(?:\.\d+)?\s*"
    r"(?:\"|″|\binch(?:es)?\b|\bin\.?\b))",
    re.I,
)
_FRACTION_RE = re.compile(r"(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)")
_PLAIN_NUM_RE = re.compile(r"\d+(?:\.\d+)?")


class _TextStripper(HTMLParser):
    """Visible text out of a stored page's HTML (script and
    style subtrees skipped) for prose scanning."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def _visible_text(html_text: str) -> str:
    stripper = _TextStripper()
    try:
        stripper.feed(html_text or "")
    except Exception:  # noqa: BLE001 — prose scanning is best-effort
        pass
    text = " ".join(stripper.parts)
    text = _FRACTION_RE.sub(
        lambda m: str(float(m.group(1)) / float(m.group(2))), text
    )
    return re.sub(r"\s+", " ", text)


_TRIGGER_RE = re.compile(
    r"\b(?:includes?|contains?|consists? of|contents)\b", re.I
)


def _text_groups(corpus: str, title_keyword: str | None = None) -> list[dict]:
    """Contents groups parsed from manufacturer prose.

    Round 19, from the live page probe: round 18 parsed the
    WHOLE page text and drowned — a real product page carries
    size statements everywhere (specs, related items), the
    parse totalled 49 against a stated 24 and the gate
    rightly stayed silent; and the one true sentence ("10mm
    - 19mm standard and deep universal, 3", 6", and 12"
    impact extensions, and a ... adapter") never names the
    sockets at all. So: parse only the windows that open at
    a contents trigger word (includes / contains / contents
    / consists of), tag each group with the keyword in its
    OWN trailing clause (the text up to the next group), and
    let a keywordless group fall back to the product title's
    keyword — the unnamed group is what the set IS."""
    groups: list[dict] = []
    seen: set = set()
    for trigger in _TRIGGER_RE.finditer(corpus):
        window = corpus[trigger.start(): trigger.start() + 240]
        for group in _groups_in_window(window, title_keyword):
            if group["kind"] == "range":
                dedupe_key = (
                    "range", group["lo"], group["hi"], group["keyword"]
                )
            else:
                dedupe_key = (
                    "list", tuple(sorted(group["sizes"])), group["keyword"]
                )
            if dedupe_key not in seen:
                seen.add(dedupe_key)
                groups.append(group)
    return groups


def _groups_in_window(window: str, title_keyword: str | None = None) -> list[dict]:
    """The contents groups inside ONE trigger window, each
    tagged with the keyword in its own trailing clause."""
    found: list[tuple[int, int, dict]] = []
    for match in _RANGE_RE.finditer(window):
        lo, hi = float(match.group(1)), float(match.group(2))
        if hi < lo:
            lo, hi = hi, lo
        found.append((match.start(), match.end(), {
            "kind": "range", "lo": lo, "hi": hi,
        }))
    for match in _LIST_RE.finditer(window):
        sizes = {float(n) for n in _PLAIN_NUM_RE.findall(match.group(1))}
        if len(sizes) >= 2:
            found.append((match.start(), match.end(), {
                "kind": "list", "sizes": sizes,
            }))
    found.sort(key=lambda item: item[0])
    groups: list[dict] = []
    for index, (start, end, group) in enumerate(found):
        seg_end = found[index + 1][0] if index + 1 < len(found) else len(window)
        segment = window[end: min(seg_end, end + 60)].lower()
        keyword = None
        best_pos = None
        for candidate in _TEXT_KEYWORDS:
            pos = segment.find(candidate)
            if pos >= 0 and (best_pos is None or pos < best_pos):
                keyword, best_pos = candidate, pos
        group["keyword"] = keyword or title_keyword
        if group["kind"] == "range":
            depth = 2 if ("deep" in segment and (
                "standard" in segment or "shallow" in segment
                or "regular" in segment
            )) else 1
            span = group["hi"] - group["lo"]
            group["count"] = (
                (int(span) + 1) * depth if span == int(span) else 0
            )
        else:
            group["count"] = len(group["sizes"])
        groups.append(group)
    return groups


def _text_makeup_witnesses(
    corpus: str, pieces: list[dict], stated: int, product_name: str = ""
) -> set[str]:
    """Model keys the page's own contents sentence witnesses.
    The parse must account for the stated count — total
    parsed pieces no more than stated, and stated no more
    than 2 past the total (an unparseable single or two,
    like an adapter, is normal) — or it witnesses nothing."""
    if not corpus or not stated:
        return set()
    title_keyword = None
    lowered_name = str(product_name or "").lower()
    for candidate in _TEXT_KEYWORDS:
        if candidate in lowered_name:
            title_keyword = candidate
            break
    # Round 20, from the second live probe: the page holds
    # SEVERAL trigger windows (this set's statement plus
    # other products' "includes" blurbs) — pooled, their
    # groups totalled 48 against a stated 24. Each window is
    # a candidate statement on its own: it must account for
    # the stated count by itself (within the slack), and
    # when several do, the closest total wins.
    best: tuple[int, list[dict]] | None = None
    for trigger in _TRIGGER_RE.finditer(corpus):
        window = corpus[trigger.start(): trigger.start() + 240]
        window_groups = [
            g for g in _groups_in_window(window, title_keyword)
            if g["keyword"] and g["count"]
        ]
        total = sum(g["count"] for g in window_groups)
        if total < 4 or total > stated or stated - total > 2:
            continue
        if best is None or total > best[0]:
            best = (total, window_groups)
    if best is None:
        return set()
    groups = best[1]
    witnessed: set[str] = set()
    for piece in pieces:
        name = str(piece.get("name") or "").lower()
        sizes = referee._piece_sizes(piece)
        if not sizes:
            continue
        for group in groups:
            if group["keyword"] not in name:
                continue
            if group["kind"] == "range" and any(
                group["lo"] <= size <= group["hi"] for size in sizes
            ):
                witnessed.add(norm_model(str(piece.get("model") or "")))
                break
            if group["kind"] == "list" and any(
                size in group["sizes"] for size in sizes
            ):
                witnessed.add(norm_model(str(piece.get("model") or "")))
                break
    return witnessed


class _Run:
    def __init__(
        self, db: Session, *, brand: str, model: str, upc: str
    ):
        self.db = db
        self.brand = brand
        self.model = model
        self.upc = upc
        self.recordings: list[dict] = []  # each gains an "rid"
        self.pages: dict[str, dict] = {}  # url -> {html, map}
        self._contents_texts: list[str] = []  # round 21: union across loads
        self._contents_text_hashes: set[int] = set()
        self.sections: dict[str, dict] = {}  # S<n> -> section record
        self.current_url: str | None = None
        self.card_union: dict[str, set[str]] = {}  # section id -> card texts
        self.piece_pages: dict[str, dict] = {}
        # Round 29: the brand recipe's members list (Snap-on
        # SET MEMBERS) once collected — model key -> member.
        self.members: dict[str, dict] = {}
        self._members_collected = False
        self.best: dict | None = None  # best (proposal, verdict)
        self.best_confirmed: set[str] = set()
        self.stale_submits = 0
        self._last_submit_sig: tuple | None = None
        self._collect_passes = 0
        self._auto_hunted = False
        self._auto_pattern = False
        self._family_hunted = False
        self.verdict: dict | None = None

    # -- evidence bookkeeping

    def _store(self, url: str, kind: str, section: str | None, payload: dict):
        try:
            evidence.store_evidence(
                self.db,
                brand=self.brand,
                model=self.model,
                url=url,
                kind=kind,
                section=section,
                payload=payload,
            )
        except Exception:  # noqa: BLE001 — bookkeeping never sinks a run
            self.db.rollback()

    def _register_recordings(
        self, recordings: list[dict], origin: str | None = None
    ) -> list[dict]:
        out = []
        for rec in recordings:
            rec = dict(rec)
            rec["rid"] = f"R{len(self.recordings) + 1}"
            # Round 9: every recording carries the page it was
            # gathered under (its origin). Replays inherit the
            # origin of the recording they replay. Assembly and
            # contents membership trust only target-origin data
            # (see _target_origins) — a search-results or
            # sibling-product response must never contribute
            # pieces to this product's set.
            rec["origin"] = origin
            self.recordings.append(rec)
            out.append(rec)
        return out

    def _target_origins(self) -> set[str]:
        """The pages that ARE this product: the URL carries
        the part number, or the page itself stated a piece
        count. Plus the brand feed fetched for this model.
        Everything else the run opened — search results,
        category pages, other products — is not a source of
        this set's contents."""
        target = norm_model(self.model)
        origins = {f"feed:{target}"}
        for url, page in self.pages.items():
            if target and target in norm_model(url):
                origins.add(url)
            elif (page.get("map") or {}).get("stated_piece_count"):
                origins.add(url)
        return origins

    def _section_record(self, url: str, section: dict) -> str:
        sid = f"S{len(self.sections) + 1}"
        self.sections[sid] = {"url": url, **section}
        return sid

    # -- tools

    def _absorb_page(self, url: str, html: str, recordings: list):
        """Register one loaded page: recordings, page map,
        section records, the card union, evidence stores.
        Shared by open_page and collect_contents."""
        registered = self._register_recordings(recordings, origin=url)
        page_map = evidence.build_page_map(
            html,
            recordings=[
                {"url": r["url"], "status": r["status"], "arrays": r["arrays"]}
                for r in registered
            ],
        )
        self.pages[url] = {"html": html, "map": page_map}
        # Round 21: accumulate the target page's visible text
        # across loads. A reload during collection can come
        # back as the raw fallback (no rendered description),
        # and overwriting the stored page silently took the
        # contents sentence — and every witness it grants —
        # away from later submits (traced run #15: a 22-of-24
        # submit fell back to 15 when the sentence vanished).
        target = norm_model(self.model)
        if target and target in norm_model(url):
            text = _visible_text(html)
            digest = hash(text)
            if digest not in self._contents_text_hashes and (
                len(self._contents_texts) < 8
            ):
                self._contents_text_hashes.add(digest)
                self._contents_texts.append(text)
        self.current_url = url
        self._store(url, "page_map", None, page_map)
        for rec in registered:
            self._store(rec["url"], "data_response", None, {"arrays": rec["arrays"]})
        sections_out = []
        for section in page_map["sections"]:
            sid = self._section_record(url, section)
            self.card_union.setdefault(sid, set()).update(
                section.get("samples") or []
            )
            sections_out.append({"id": sid, **section})
        return page_map, registered, sections_out

    def _contents_card_texts(self) -> set[str]:
        """The union of VISIBLE set-contents cards this run
        has seen, across every load of every page."""
        texts: set[str] = set()
        for sid, section in self.sections.items():
            if (section.get("keyword") or "") in _CONTENTS_KEYWORDS:
                texts |= self.card_union.get(sid, set())
        return texts

    def tool_open_page(self, args: dict) -> str:
        url = str(args.get("url") or "")
        html, _media, recordings, view = _load_page(url)
        page_map, registered, sections_out = self._absorb_page(
            url, html, recordings
        )
        result = {
            "title": page_map["title"],
            "stated_piece_count": page_map["stated_piece_count"],
            "jsonld_products": page_map["jsonld_products"],
            "sections": sections_out,
            "data_responses": [
                {"id": r["rid"], "url": r["url"], "arrays": r["arrays"]}
                for r in registered
            ],
            "view": view,
        }
        if view != "rendered":
            result["note"] = (
                "Browser view unavailable for this page — you are "
                "reading the raw download: tab content and data "
                "responses are missing. Facts here are thinner; "
                "prefer another source or the brand feed."
            )
        return json.dumps(result)[:12_000]

    def tool_read_section(self, args: dict) -> str:
        sid = str(args.get("section_id") or "")
        section = self.sections.get(sid)
        if section is None:
            return json.dumps({"error": f"unknown section {sid}"})
        page = self.pages.get(section["url"]) or {}
        html = page.get("html") or ""
        # Re-derive the section's full card list from the DOM.
        full = evidence.build_page_map(html)
        cards: list[str] = []
        for candidate in full["sections"]:
            if candidate["keyword"] == section["keyword"] and candidate[
                "heading"
            ] == section["heading"]:
                cards = candidate.get("samples") or []
                break
        self.card_union.setdefault(sid, set()).update(cards)
        return json.dumps(
            {"section": sid, "keyword": section["keyword"], "cards": cards}
        )[:12_000]

    def tool_read_data_response(self, args: dict) -> str:
        rid = str(args.get("response_id") or "")
        path = str(args.get("path") or "$")
        for rec in self.recordings:
            if rec["rid"] == rid:
                recorder = evidence.ResponseRecorder()
                recorder.recordings = self.recordings
                node = recorder.data_at(rec["url"], path)
                return json.dumps(node, default=str)[:12_000]
        return json.dumps({"error": f"unknown response {rid}"})

    def tool_replay_data_response(self, args: dict) -> str:
        rid = str(args.get("response_id") or "")
        target = next(
            (r for r in self.recordings if r["rid"] == rid), None
        )
        if target is None:
            return json.dumps({"error": f"unknown response {rid}"})
        before = set()
        for rec in self.recordings:
            if rec["url"] == target["url"]:
                before |= _tokens(json.dumps(rec["data"], default=str))
        content_type, body = _fetch_url(target["url"])
        fresh = evidence.ResponseRecorder()
        fresh.offer(target["url"], 200, content_type, body)
        if not fresh.recordings:
            return json.dumps({"new_part_numbers": 0, "note": "replay returned no JSON"})
        registered = self._register_recordings(
                fresh.recordings, origin=target.get("origin"))
        after = _tokens(json.dumps(fresh.recordings[0]["data"], default=str))
        self._store(target["url"], "data_response", None, {"arrays": fresh.recordings[0]["arrays"]})
        return json.dumps(
            {
                "new_response_id": registered[0]["rid"],
                "new_part_numbers": len(after - before),
                "arrays": fresh.recordings[0]["arrays"],
            }
        )

    def tool_collect_pieces(self, args: dict) -> str:
        """Union a rotating set-contents response IN CODE.

        Live evidence (2026-11-20, every driver model): a big
        set's contents endpoint serves a random slice per load,
        and models asked to replay it by hand submit early or
        run out of steps at 6–7 of 24 pieces. The union loop is
        deterministic work, so code does it: replay up to 8
        times, stop at the stated count or after 3 dry replays,
        and hand back the whole list at once."""
        rid = str(args.get("response_id") or "")
        target = next(
            (r for r in self.recordings if r["rid"] == rid), None
        )
        if target is None:
            return json.dumps({"error": f"unknown response {rid}"})
        stated = None
        for page in self.pages.values():
            count = (page.get("map") or {}).get("stated_piece_count")
            if count:
                stated = max(stated or 0, int(count))
        union: dict[str, dict] = {}

        def absorb(data) -> int:
            added = 0
            for item in _extract_products(data):
                key = norm_model(item["model"])
                if key and key not in union:
                    union[key] = item
                    added += 1
            return added

        for rec in self.recordings:
            if rec["url"] == target["url"]:
                absorb(rec.get("data"))
        rids = [target["rid"]]
        dry = 0
        for _ in range(8):
            if stated is not None and len(union) >= stated:
                break
            if dry >= 3:
                break
            try:
                content_type, body = _fetch_url(target["url"])
            except Exception:  # noqa: BLE001 — a failed replay is a dry one
                dry += 1
                continue
            fresh = evidence.ResponseRecorder()
            fresh.offer(target["url"], 200, content_type, body)
            if not fresh.recordings:
                dry += 1
                continue
            registered = self._register_recordings(
                fresh.recordings, origin=target.get("origin"))
            rids.append(registered[0]["rid"])
            self._store(
                target["url"], "data_response", None,
                {"arrays": fresh.recordings[0]["arrays"]},
            )
            if absorb(fresh.recordings[0].get("data")):
                dry = 0
            else:
                dry += 1
        pieces = sorted(union.values(), key=lambda p: p["model"])
        return json.dumps(
            {
                "collected": len(pieces),
                "stated": stated,
                "complete": stated is not None and len(pieces) >= stated,
                "response_ids": rids,
                "pieces": pieces,
                "note": (
                    "Propose these pieces citing the response ids "
                    "above as evidence; open_piece a few to confirm "
                    "prices/photos where the list lacks them."
                ),
            }
        )[:12_000]

    def tool_collect_contents(self, args: dict) -> str:
        """Union the VISIBLE set-contents cards across reloads,
        IN CODE — the primary gathering path (Ryan's standing
        order: browse like a person). A big set's page shows a
        rotating slice of its contents; a person flipping
        through it gathers the whole list by reloading. This
        does the same: reload the page up to 6 times, union the
        contents cards each load shows, stop at the stated
        count or after 3 dry reloads. Nothing here knows any
        site's data plumbing — the cards are what the page
        prints, part numbers included."""
        url = str(args.get("url") or self.current_url or "")
        if not url:
            return json.dumps({"error": "no page open yet"})
        stated = None
        for page in self.pages.values():
            count = (page.get("map") or {}).get("stated_piece_count")
            if count:
                stated = max(stated or 0, int(count))
        seen = self._contents_card_texts()
        dry = 0
        for _ in range(6):
            if stated is not None and len(seen) >= stated:
                break
            if dry >= 3:
                break
            try:
                html, _media, recordings, _view = _load_page(url)
            except Exception:  # noqa: BLE001 — a failed load is a dry one
                dry += 1
                continue
            self._absorb_page(url, html, recordings)
            now = self._contents_card_texts()
            if len(now) > len(seen):
                dry = 0
            else:
                dry += 1
            seen = now
        cards = sorted(seen)
        return json.dumps(
            {
                "collected_cards": len(cards),
                "stated": stated,
                "complete": stated is not None and len(cards) >= stated,
                "cards": cards[:48],
                "note": (
                    "These are the contents cards the page itself "
                    "shows, gathered across loads. Propose the "
                    "pieces from them, citing the section ids "
                    "from open_page as evidence; open_piece to "
                    "confirm a piece's own price and photo."
                ),
            }
        )[:12_000]

    def tool_collect_members(self, args: dict) -> str:
        """Round 29 (brand recipes): for a brand whose store
        keeps a set's contents on a dedicated members page
        (Snap-on's SET MEMBERS), load that page IN CODE and
        read the member rows the page prints — every piece
        with its price and photo. The members list is the
        manufacturer's own contents list: the members join
        the system's assembly and witness membership as
        contents (class C). The recipe supplies only the
        address; every fact comes from the page itself."""
        url = recipes.members_url(self.brand, self.model)
        if not url:
            return json.dumps(
                {"error": "no members recipe for this brand"}
            )
        self._members_collected = True
        try:
            html, _media, recordings, _view = _load_page(url)
        except Exception as exc:  # noqa: BLE001 — reported, never a crash
            return json.dumps(
                {"error": f"members page failed to load: {exc}"}
            )
        self._absorb_page(url, html, recordings)
        target = norm_model(self.model)
        for member in recipes.parse_members(html):
            key = norm_model(member.get("model") or "")
            if key and key != target:
                self.members[key] = member
        return json.dumps(
            {
                "members_url": url,
                "members_found": len(self.members),
                "members": [
                    m.get("model") for m in self.members.values()
                ][:48],
                "note": (
                    "These are the members the manufacturer's "
                    "own set-members page lists for this set, "
                    "with the prices and photos printed there. "
                    "They are in the system's assembly now — "
                    "submit, then hunt only what is still "
                    "missing."
                ),
            }
        )[:8_000]

    def tool_interact(self, args: dict) -> str:
        if not self.current_url:
            return json.dumps({"error": "no page is open"})
        url = self.current_url
        before = {
            sid: set(texts) for sid, texts in self.card_union.items()
        }
        out = self.tool_open_page({"url": url})
        new_cards = {}
        for sid, texts in self.card_union.items():
            fresh = texts - before.get(sid, set())
            if fresh:
                new_cards[sid] = len(fresh)
        return json.dumps({"reloaded": url, "new_cards_by_section": new_cards})

    def tool_site_search(self, args: dict) -> str:
        site = str(args.get("site") or "")
        query = str(args.get("query") or "")
        results = ai_service.web_search(
            self.db, f"site:{site} {query}", max_results=8
        )
        return json.dumps(results)[:8_000]

    def tool_open_piece(self, args: dict) -> str:
        url = str(args.get("url") or "")
        page = _piece_page(url)
        target = norm_model(self.model)
        found = None
        for candidate in page.get("candidates") or []:
            if norm_model(str(candidate.get("model") or "")):
                found = candidate
                break
        if found is None:
            return json.dumps({"found": False, "url": url})
        key = norm_model(str(found.get("model") or ""))
        entry = {
            "found": True,
            "url": url,
            "model": str(found.get("model") or ""),
            "msrp": found.get("msrp"),
            "image_url": found.get("image"),
            "brand": found.get("brand"),
            "drive": None,
            "name": found.get("name"),
            "size": found.get("size"),
        }
        self.piece_pages[key] = entry
        return json.dumps({"piece": key, **entry})[:4_000]

    def hunt_models(
        self, models: list[str], domain: str, target_url: str = ""
    ) -> list[str]:
        """Open the own pages of the given models, in code:
        site-search the exact model on the manufacturer's
        domain, open the result whose URL carries the model
        (else the first result). Returns the models whose
        pages were found. Used by the driver loop's SYSTEM
        HUNT (round 12) and SYSTEM PATTERN HUNT (round 14) —
        deterministic gathering the driver kept not doing.
        Round 28: when search surfaces no URL carrying the
        model (traced run #19: the exact-model search for
        two true pieces returned a catalog PDF and a junk
        search page, and the hunt died there), fall back to
        the sibling URL — the target page's own path with
        its model segment swapped for the piece's, the slug
        dropped. The shape is learned from the page the run
        already opened, never coded per brand; a wrong
        guess simply finds nothing."""
        hunted = []
        for model in models:
            try:
                results = json.loads(
                    self.tool_site_search({"site": domain, "query": model})
                )
            except Exception:  # noqa: BLE001 — a failed hunt is data
                results = []
            wanted = norm_model(model)
            url = None
            for entry in results or []:
                candidate = str(entry.get("url") or "")
                if wanted and wanted in norm_model(candidate):
                    url = candidate
                    break
            if url is None and results:
                url = str(results[0].get("url") or "") or None
            found = False
            if url:
                try:
                    out = json.loads(self.tool_open_piece({"url": url}))
                    found = bool(out.get("found"))
                except Exception:  # noqa: BLE001
                    found = False
            if not found and target_url:
                sibling = self._sibling_url(target_url, model)
                if sibling and sibling != url:
                    try:
                        out = json.loads(
                            self.tool_open_piece({"url": sibling})
                        )
                        found = bool(out.get("found"))
                    except Exception:  # noqa: BLE001
                        found = False
            if found:
                hunted.append(model)
        return hunted

    def _sibling_url(self, target_url: str, model: str) -> str | None:
        """The target page's URL with the target model's
        own path segment replaced by `model`'s normalized
        form, dropping any slug segments after it. None
        when the target URL carries no such segment."""
        from urllib.parse import urlparse, urlunparse

        try:
            parts = urlparse(target_url)
        except Exception:  # noqa: BLE001
            return None
        target_key = norm_model(self.model)
        wanted = norm_model(model)
        if not target_key or not wanted:
            return None
        segments = [s for s in parts.path.split("/") if s]
        raw = str(model or "").strip().lower()
        for idx, segment in enumerate(segments):
            if norm_model(segment) == target_key:
                new_path = "/" + "/".join(
                    segments[:idx] + [raw]
                ) + "/"
                return urlunparse(
                    (parts.scheme, parts.netloc, new_path, "", "", "")
                )
        return None

    def tool_read_feed(self, args: dict) -> str:
        from app.modules.catalog import feeds
        from app.modules.catalog.normalize import norm_brand as _nb

        if _nb(self.brand) != "mac":
            return json.dumps({"feed": None, "note": "no feed for this brand"})
        result = feeds.mac_product(self.model)
        if result is None:
            return json.dumps({"feed": None, "note": "the feed has nothing for this part"})
        recording = {
            "url": result.get("source_url") or "",
            "status": 200,
            "arrays": [
                {
                    "path": "$.pieces",
                    "count": len(result.get("pieces") or []),
                    "keys": ["model", "msrp", "name"],
                }
            ],
            "data": {
                "fields": result.get("fields") or {},
                "pieces": result.get("pieces") or [],
            },
        }
        registered = self._register_recordings(
            [recording], origin=f"feed:{norm_model(self.model)}")
        self._store(
            recording["url"], "data_response", None, {"arrays": recording["arrays"]}
        )
        return json.dumps(
            {
                "evidence_id": registered[0]["rid"],
                "fields": result.get("fields") or {},
                "pieces": result.get("pieces") or [],
                "photos": result.get("photos") or [],
                "specs": result.get("specs") or {},
            },
            default=str,
        )[:12_000]

    def tool_library_lookup(self, args: dict) -> str:
        result = library.library_result(
            self.db, brand=self.brand, model=self.model, upc=self.upc
        )
        piece_model = str(args.get("piece_model") or "")
        sets = library.sets_containing(self.db, piece_model) if piece_model else []
        return json.dumps(
            {
                "library": result,
                "sets_containing_piece": [
                    s["fields"].get("model") for s in sets
                ],
            },
            default=str,
        )[:8_000]

    def _evidence_texts(self) -> dict[str, str]:
        """Every evidence id this run actually produced, with
        the text behind it — the registry a proposal's quotes
        are checked against. A citation the run never produced
        is not evidence."""
        texts: dict[str, str] = {}
        for rec in self.recordings:
            texts[rec["rid"]] = json.dumps(rec["data"], default=str)
        for sid, cards in self.card_union.items():
            texts[sid] = " ".join(sorted(cards))
        for key, page in self.piece_pages.items():
            texts[f"piece:{key}"] = (
                f"{page.get('name') or ''} {key} "
                f"{page.get('msrp') or ''} {page.get('image_url') or ''}"
            )
        return texts

    def _assembled_pieces(self) -> dict[str, dict]:
        """Round 8 (Ryan's rethink, 2026-11-21): the SYSTEM
        assembles the piece list from what the run itself
        gathered — the AI stops carrying piece facts. Three
        system sources, richest last: visible contents cards
        (part number + name as printed on the page), recorded
        data responses (the round-5 extractor), and piece
        pages the run opened (name/price/photo from the
        piece's own page). Every assembled piece carries
        evidence pointing at the source the system took it
        from, in the source's own words, so grounding holds
        by construction. The referee still judges the
        assembly — cross-sell, brand, drive, language and
        photo rules all still apply."""
        assembled: dict[str, dict] = {}
        target_key = norm_model(self.model)

        def offer(model, name=None, msrp=None, image_url=None, evidence=None):
            key = norm_model(str(model or ""))
            if not key or key == target_key:
                # A product is never its own piece (the set's
                # own entry rides in its page data).
                return
            piece = assembled.setdefault(
                key,
                {
                    "model": str(model),
                    "name": name,
                    "msrp": msrp,
                    "image_url": image_url,
                    "evidence": [],
                },
            )
            if name and not piece.get("name"):
                piece["name"] = name
            if msrp is not None and piece.get("msrp") is None:
                piece["msrp"] = msrp
            if image_url and not piece.get("image_url"):
                piece["image_url"] = image_url
            for entry in evidence or []:
                if entry not in piece["evidence"]:
                    piece["evidence"].append(entry)

        # Visible contents cards — what the page prints.
        # Scoped to target pages like everything else in the
        # assembly (round 9).
        target_origins = self._target_origins()
        for sid, section in self.sections.items():
            if (section.get("keyword") or "") not in _CONTENTS_KEYWORDS:
                continue
            if section.get("url") not in target_origins:
                continue
            for card in self.card_union.get(sid, set()):
                match = _PART_NO_RE.search(card)
                if not match:
                    continue
                name = card[: match.start()].strip(" \t-—–·|")
                offer(
                    match.group(1),
                    name=name if len(name) >= 3 else None,
                    evidence=[{"id": sid, "quote": card}],
                )
        # Recorded data responses — but ONLY this product's
        # own page data (round 9): the first assembly run
        # harvested a search-results response and confirmed
        # 29 pieces for a 24-piece set, including the MT4779*
        # similar-products wrenches and two other sets. A data
        # response contributes pieces only when it was
        # recorded under a target page (or the brand feed).
        for rec in self.recordings:
            if rec.get("origin") not in target_origins:
                continue
            for product in _extract_products(rec.get("data")):
                offer(
                    product.get("model"),
                    name=product.get("name"),
                    msrp=product.get("msrp"),
                    image_url=product.get("image_url"),
                    evidence=[{"id": rec["rid"], "quote": str(product.get("model"))}],
                )
        # Round 29: the brand recipe's members list — the
        # manufacturer's own set-contents page, read in code.
        for key, member in self.members.items():
            offer(
                member.get("model"),
                name=member.get("name"),
                msrp=member.get("msrp"),
                image_url=member.get("image_url"),
                evidence=[
                    {"id": f"members:{key}", "quote": str(member.get("model"))}
                ],
            )
        # Piece pages the run opened — the richest source.
        for key, page in self.piece_pages.items():
            if not page.get("found"):
                continue
            offer(
                page.get("model") or key,
                name=page.get("name"),
                msrp=page.get("msrp"),
                image_url=page.get("image_url"),
                evidence=[
                    {"id": f"piece:{key}", "quote": str(page.get("name") or key)}
                ],
            )
        return assembled

    def tool_submit(self, args: dict) -> str:
        proposal = _sanitize_proposal(args.get("proposal") or {})
        if proposal.get("status") == "not_found":
            # Round 26: a not_found submit cannot erase a
            # judged FOUND verdict from earlier in the same
            # run. 106TMUA trace #3: the driver judged a
            # partial (set identified, count stated), wandered,
            # then submitted not_found in frustration — and
            # the run reported the product missing entirely.
            # Giving up is not evidence of absence.
            if self.best is not None:
                standing = self.best[1]
                return json.dumps(
                    {
                        "verdict": standing.get("status"),
                        "confirmed": len(standing.get("confirmed") or []),
                        "note": (
                            "not_found refused: this run already "
                            "judged the product found (partial). "
                            "Keep working the gaps or stop "
                            "submitting — the partial stands."
                        ),
                    }
                )
            self.verdict = {"status": "not_found", "confirmed": []}
            return json.dumps({"verdict": "not_found"})
        # Round 9: an unchanged resubmit is refused without
        # judging. The 2026-11-21 traced run burned its last
        # turns resubmitting the identical proposal after the
        # referee had named the missing pieces — the run ended
        # on stale submits with the pieces still ungathered.
        # The signature covers the proposal's piece set plus
        # everything the run has gathered since: if neither
        # changed, judging again can only repeat the verdict.
        sig = (
            frozenset(
                norm_model(str(p.get("model") or ""))
                for p in proposal.get("pieces") or []
            ),
            len(self.recordings),
            len(self.piece_pages),
            sum(len(cards) for cards in self.card_union.values()),
        )
        if self._last_submit_sig is not None and sig == self._last_submit_sig:
            self.stale_submits += 1
            return json.dumps({
                "verdict": "unchanged",
                "next": (
                    "This proposal and everything gathered are "
                    "identical to your last submit — the verdict "
                    "cannot change. Gather something new first: "
                    "open the named pieces' own pages, collect "
                    "the contents again, or replay a data "
                    "response. Then submit."
                ),
            })
        self._last_submit_sig = sig
        # Grounding, enforced by the driver before the referee
        # sees the proposal: a piece's evidence counts only
        # when the cited id is one this run produced AND the
        # quote actually appears in it. The model cannot mint
        # evidence by citing ids or quotes that don't exist.
        registry = self._evidence_texts()
        for piece in proposal.get("pieces") or []:
            valid = []
            for entry in piece.get("evidence") or []:
                if not isinstance(entry, dict):
                    continue
                source_text = registry.get(str(entry.get("id") or ""))
                quote = " ".join(str(entry.get("quote") or "").split()).lower()
                if source_text and quote and quote in " ".join(source_text.split()).lower():
                    valid.append(entry)
            piece["evidence"] = valid
        # Round 8: merge the SYSTEM's assembly of pieces from
        # what the run gathered (cards, data responses, opened
        # piece pages) into the proposal. A proposed piece the
        # system also gathered gains the system's evidence —
        # tonight's live failure was 8 genuinely opened pieces
        # dropped as "no evidence" because the AI's citation
        # form didn't match the registry, while the run's own
        # records held every fact. Assembly grants evidence,
        # never immunity: the referee's cross-sell, brand,
        # drive, language and photo rules still judge them.
        assembled = self._assembled_pieces()
        if assembled:
            pieces = proposal.setdefault("pieces", [])
            by_key = {
                norm_model(str(p.get("model") or "")): p for p in pieces
            }
            for key, sys_piece in assembled.items():
                existing = by_key.get(key)
                if existing is None:
                    pieces.append(sys_piece)
                    by_key[key] = sys_piece
                    continue
                for entry in sys_piece["evidence"]:
                    if entry not in (existing.get("evidence") or []):
                        existing.setdefault("evidence", []).append(entry)
                for field in ("name", "msrp", "image_url"):
                    if not existing.get(field) and sys_piece.get(field):
                        existing[field] = sys_piece[field]
        # Contents membership comes only from what the SYSTEM
        # observed — contents-labeled sections and recorded
        # data responses — never from the proposal's own
        # source labels.
        contents_models: set[str] = set()
        cross_models: set[str] = set()
        contents_images: set[str] = set()
        # Round 9: membership tokens come only from TARGET
        # pages and target-origin data — the same scoping as
        # the assembly. Tokens from a search-results page once
        # put the similar-products wrenches "in contents",
        # which disarmed the referee's cross-sell exclusion.
        target_origins = self._target_origins()
        # Round 10 membership witnesses (see referee.judge):
        # C = visible contents cards + the brand feed's set
        # list; D = target page data; P = opened piece page.
        membership: dict[str, set[str]] = {}

        def _witness(key: str, cls: str) -> None:
            if key:
                membership.setdefault(key, set()).add(cls)

        for sid, section in self.sections.items():
            if section.get("url") not in target_origins:
                continue
            tokens: set[str] = set()
            for text in self.card_union.get(sid, set()):
                tokens |= _tokens(text)
                # Round 22: short models (BXP6V) never survive
                # _tokens — it demands 2+ characters after the
                # first digit — so a contents card's printed
                # Part No is read directly, the same way the
                # assembly reads it. Without this, a recording
                # whose only overlap with the cards is a short
                # model classes as weak data and its pieces
                # lose their contents witness.
                for match in re.finditer(
                    r"(?i)\bpart\s*no\.?\s*:?\s*([A-Za-z0-9][A-Za-z0-9.\-]*)",
                    text,
                ):
                    tokens.add(norm_model(match.group(1)))
            keyword = section.get("keyword") or ""
            if keyword in _CROSS_SELL_KEYWORDS:
                cross_models |= tokens
            if keyword in _CONTENTS_KEYWORDS:
                contents_models |= tokens
                for token in tokens:
                    _witness(token, "C")
        card_tokens = set(contents_models)
        # Round 27: the piece count the run can stand behind —
        # the proposal's stated count and the TARGET page's own
        # stated count (sibling pages' counts never enter: a
        # 15-piece sibling's page was opened during the
        # SMM12SBRPT runs).
        known_stated = int(proposal.get("stated_piece_count") or 0)
        for page_url, page in self.pages.items():
            if norm_model(self.model) not in norm_model(page_url):
                continue
            count = (page.get("map") or {}).get("stated_piece_count")
            if count:
                known_stated = max(known_stated, int(count))
        for rec in self.recordings:
            if rec.get("origin") not in target_origins:
                continue
            contents_models |= _tokens(json.dumps(rec["data"], default=str))
            # The feed's piece list IS the set-contents list
            # (the adapter reads exactly that list), so feed
            # pieces witness as contents. Page data splits by
            # kind (round 15): an array whose models overlap
            # the VISIBLE contents cards is the set's own
            # contents data (strong D); any other array on the
            # page — the related-products data rides the same
            # page — is weak d, which can support a makeup fit
            # but can never confirm with just an opened page.
            # Round 27: strong D is earned per array only when
            # the array is SET-SIZED. The SETW3B page carries a
            # 10-product bundle (the 3 true wrenches plus
            # sunglasses, two impact wrenches and three fellow
            # sets) that overlaps the contents cards — round
            # 15's any-overlap rule stamped the whole bundle D
            # and the sunglasses confirmed in all three
            # bake-off runs. An array bigger than the set (or
            # of unknown size) now witnesses per product: card
            # members keep D, the rest fall to weak d.
            extracted = _extract_products(rec.get("data"))
            if str(rec.get("origin") or "").startswith("feed:"):
                witness_cls = "C"
                per_product = False
            elif not known_stated or len(extracted) > known_stated:
                witness_cls = "d"
                per_product = True
            elif any(
                norm_model(str(p.get("model") or "")) in card_tokens
                for p in extracted
            ):
                witness_cls = "D"
                per_product = False
            else:
                witness_cls = "d"
                per_product = False
            for product in extracted:
                key = norm_model(str(product.get("model") or ""))
                _witness(
                    key,
                    "D" if (per_product and key in card_tokens) else witness_cls,
                )
                # Photos carried by the page's own data are
                # contents photos for provenance purposes
                # (this set sat unfilled from Phase 3 to
                # round 8; round 10 moved the fill into this
                # loop — it previously ran after the loop over
                # the last recording only, and crashed a submit
                # outright when a run had no recordings).
                if product.get("image_url"):
                    contents_images.add(product["image_url"])
        # Round 29: recipe members ARE the manufacturer's
        # own contents list (the SET MEMBERS page) — they
        # witness as contents and stand in contents_models,
        # so the cross-sell exclusion can never drop one.
        for key in self.members:
            _witness(key, "C")
            contents_models.add(key)
        # Round 29: a piece page witnesses (P) only from the
        # brand's own ground — the registrable domain of a
        # page this run opened FOR THIS PRODUCT, or the
        # recipe's official domains. A foreign mirror proved
        # to be a live hazard in the 106TMUA traces (a
        # Vietnam mirror served a VND price for a US part):
        # it shows a product exists somewhere, but it is not
        # the manufacturer's page and witnesses nothing.
        allowed_domains = {
            _reg_domain(u) for u in target_origins if u.startswith("http")
        }
        allowed_domains |= set(recipes.official_domains(self.brand))
        for key, page in self.piece_pages.items():
            page_url = str(page.get("url") or "")
            if (
                allowed_domains
                and page_url
                and _reg_domain(page_url) not in allowed_domains
            ):
                continue
            _witness(key, "P")
        # Round 31: the CLOSED manufacturer lists this run
        # holds — the brand feed's piece list for this set
        # and any recipe members — state the set's count
        # between them (see referee.judge's contents_count).
        closed_models: set[str] = set(self.members)
        contents_complete = False
        for rec in self.recordings:
            if not str(rec.get("origin") or "").startswith("feed:"):
                continue
            data = rec.get("data") or {}
            if isinstance(data, dict) and isinstance(data.get("pieces"), list):
                if data["pieces"]:
                    contents_complete = True
                for piece in data["pieces"]:
                    key = norm_model(str(piece.get("model") or ""))
                    if key:
                        closed_models.add(key)
        contents_count = len(closed_models) if closed_models else None
        # The stated count the run's own pages announced —
        # the referee judges the proposal against the evidence,
        # not against the proposal's own claim.
        evidence_stated = None
        for page in self.pages.values():
            count = (page.get("map") or {}).get("stated_piece_count")
            if count:
                evidence_stated = max(evidence_stated or 0, int(count))
        # A brand feed that listed this product's pieces is
        # evidence of the count too (live failure, 2026-11-20:
        # a 9-piece Mac set verified as a bare product because
        # only page titles fed this floor and the agent never
        # opened a page — it read the feed and stopped).
        for rec in self.recordings:
            data = rec.get("data") or {}
            if isinstance(data, dict) and isinstance(data.get("pieces"), list):
                if data["pieces"]:
                    evidence_stated = max(
                        evidence_stated or 0, len(data["pieces"])
                    )
        # The library's own record of this product is a floor
        # too — a minimum to beat, never a source of facts:
        # when the library already knows this part as a set of
        # N pieces, a bare-product proposal cannot verify
        # (live failure, 2026-11-20: SMUPM96TR verified with
        # zero pieces via a path that read neither the feed
        # nor a page stating the count).
        hint = None
        try:
            hint = library.library_result(
                self.db, brand=self.brand, model=self.model, upc=self.upc
            )
        except Exception:
            hint = None
        if hint:
            known = hint.get("piece_count") or len(hint.get("pieces") or [])
            if known and int(known) >= 2:
                evidence_stated = max(evidence_stated or 0, int(known))
        # Round 18: the manufacturer's own contents sentence,
        # read from the target pages' stored HTML by the
        # SYSTEM, witnesses membership as class M — no driver
        # transcription in the path (see _text_makeup_witnesses).
        stated_here = max(
            int(proposal.get("stated_piece_count") or 0), evidence_stated or 0
        )
        if stated_here >= 2:
            corpus_parts = [
                str((proposal.get("product") or {}).get("description") or ""),
                str(proposal.get("description") or ""),
                *self._contents_texts,
            ]
            text_witnessed = _text_makeup_witnesses(
                " ".join(corpus_parts),
                proposal.get("pieces") or [],
                stated_here,
                product_name=str(
                    (proposal.get("product") or {}).get("name") or ""
                ),
            )
            for key in text_witnessed:
                if key:
                    membership.setdefault(key, set()).add("M")
        try:
            verdict = referee.judge(
                proposal,
                cross_sell_models=cross_models,
                contents_models=contents_models,
                contents_images=contents_images,
                piece_pages=self.piece_pages,
                evidence_stated_count=evidence_stated,
                membership=membership,
                contents_count=contents_count,
                contents_complete=contents_complete,
            )
        except Exception:  # noqa: BLE001 — a submit must ALWAYS produce a verdict
            # Round 16: traced run #11 died silently because
            # the AI wrote makeup sizes as "10mm" and the
            # referee's bare float() raised; the loop turned
            # the crash into a tool error and the run never
            # recovered. The referee now parses tolerantly —
            # and if judging still fails on some future
            # AI-shaped input, retry once WITHOUT the makeup
            # (the AI-shaped risk surface) so the run gets a
            # verdict, degraded but alive.
            proposal = {**proposal, "makeup": []}
            verdict = referee.judge(
                proposal,
                cross_sell_models=cross_models,
                contents_models=contents_models,
                contents_images=contents_images,
                piece_pages=self.piece_pages,
                evidence_stated_count=evidence_stated,
                membership=membership,
                contents_count=contents_count,
                contents_complete=contents_complete,
            )
            verdict.setdefault("warnings", []).append(
                "the makeup could not be read and was ignored"
            )
        confirmed_keys = {
            norm_model(str(p.get("model") or "")) for p in verdict["confirmed"]
        }
        if self.best is None or len(confirmed_keys) > len(self.best_confirmed):
            self.best = (proposal, verdict)
            self.stale_submits = 0
        else:
            self.stale_submits += 1
        self.best_confirmed = confirmed_keys | self.best_confirmed if self.best else confirmed_keys
        self.verdict = verdict
        result = {
            "verdict": verdict["status"],
            "confirmed": len(verdict["confirmed"]),
            "dropped": verdict["dropped"],
            "unconfirmed": verdict["unconfirmed"],
            "gaps": verdict["gaps"],
            "warnings": verdict["warnings"],
        }
        if verdict["status"] == "partial":
            # A submit is a checkpoint, not the end of the run:
            # say so in the result itself, where the driver
            # model cannot miss it (left to the instructions
            # alone, drivers stopped after one partial submit).
            result["next"] = (
                "This run is NOT over. Work the gaps above — "
                "replay data responses for more pieces, open "
                "piece pages, read the feed — then submit again "
                "with everything confirmed so far PLUS the new "
                "evidence. Stop only when verified or when the "
                "gaps honestly cannot be filled."
            )
            # Round 9: name the no-evidence pieces explicitly.
            # The 2026-11-21 traced run listed BUP13M6V,
            # BUP17M6V, BUP18M6V as unconfirmed "no evidence"
            # and the driver resubmitted unchanged instead of
            # going to get them — the generic hint was ignored,
            # so the result now names the exact next job.
            no_evidence = [
                str(u.get("model"))
                for u in verdict["unconfirmed"]
                if u.get("reason") == "no evidence" and u.get("model")
            ]
            if no_evidence:
                result["next"] += (
                    " Pieces with NO evidence: "
                    + ", ".join(no_evidence[:8])
                    + " — open each one's own page (site_search "
                    "the exact model, then open_piece) or collect "
                    "it from the set contents / data responses. "
                    "Do not resubmit until you have gathered "
                    "something new."
                )
            # Round 12: name the membership-unconfirmed pieces
            # too (round 10's reasons) — trace 7 ended with
            # five true pieces stuck at "seen only in: D"
            # because the generic hint never named them.
            data_only = [
                str(u.get("model"))
                for u in verdict["unconfirmed"]
                if _witnesses_of(u.get("reason")) <= {"D", "d"}
                and _witnesses_of(u.get("reason"))
                and u.get("model")
            ]
            if data_only:
                result["next"] += (
                    " Pieces seen only in the page's data: "
                    + ", ".join(data_only[:8])
                    + " — each needs a second witness: open its "
                    "own page (site_search the exact model, then "
                    "open_piece)."
                )
            page_only = [
                str(u.get("model"))
                for u in verdict["unconfirmed"]
                if _witnesses_of(u.get("reason")) == {"P"}
                and u.get("model")
            ]
            if page_only:
                result["next"] += (
                    " Pieces whose pages you opened but which "
                    "never appeared in the set's contents: "
                    + ", ".join(page_only[:8])
                    + " — each needs a contents witness: run "
                    "collect_contents / collect_pieces again so "
                    "it appears in the set's own list."
                )
        return json.dumps(result)[:8_000]


_HANDLERS = {
    "open_page": _Run.tool_open_page,
    "read_section": _Run.tool_read_section,
    "read_data_response": _Run.tool_read_data_response,
    "replay_data_response": _Run.tool_replay_data_response,
    "collect_pieces": _Run.tool_collect_pieces,
    "collect_contents": _Run.tool_collect_contents,
    "collect_members": _Run.tool_collect_members,
    "interact": _Run.tool_interact,
    "site_search": _Run.tool_site_search,
    "open_piece": _Run.tool_open_piece,
    "read_feed": _Run.tool_read_feed,
    "library_lookup": _Run.tool_library_lookup,
    "submit": _Run.tool_submit,
}


def _result_from(run: _Run, proposal: dict, verdict: dict) -> dict:
    proposal = _sanitize_proposal(proposal)
    product = proposal.get("product") or {}
    fields = {
        key: product.get(key)
        for key in ("name", "brand", "model", "category", "size", "msrp", "description")
        if product.get(key) not in (None, "")
    }
    fields.setdefault("brand", run.brand)
    fields.setdefault("model", run.model)
    specs = {}
    for spec in product.get("specs") or []:
        if isinstance(spec, dict) and spec.get("name"):
            specs[str(spec["name"])] = spec.get("value")
    warranty = product.get("warranty") or {}
    return {
        "fields": fields,
        "pieces": [
            {
                "name": piece.get("name") or "",
                "model": piece.get("model"),
                "msrp": piece.get("msrp"),
                "image_url": piece.get("image_url"),
            }
            for piece in verdict["confirmed"]
        ],
        "piece_count": proposal.get("stated_piece_count"),
        "photos": list(product.get("photos") or []),
        "specs": specs,
        "warranty_type": warranty.get("type"),
        "warranty_months": warranty.get("months"),
        "warranty_terms": warranty.get("terms"),
        "source_name": fields.get("brand") or "Catalog agent",
        "source_url": run.current_url,
        "image_url": (product.get("photos") or [None])[0],
        "ai_used": True,
        "agent_status": verdict["status"],
        "agent_gaps": verdict.get("gaps") or [],
    }


def run_agent_lookup(
    db: Session,
    *,
    brand: str = "",
    model: str = "",
    upc: str = "",
    recon_url: str = "",
) -> dict | None:
    """One agent run for a part number. Returns the grounded
    result shape (with agent_status / agent_gaps), or None
    when the AI seam isn't configured — the caller falls back
    to the old walk, so the agent can never make a lookup
    worse than today.

    recon_url (row 319, built for the TEST AI sandbox; row
    329 promoted it to production) is the maker's own
    product page from the Firecrawl recon index: the
    opening message hands it to the agent as the first
    page to open. Directions, not facts — the referee
    still verifies everything off the opened page."""
    if not ai_service.ai_configured(db):
        return None
    run = _Run(db, brand=brand, model=model, upc=upc)
    hints = library.library_result(db, brand=brand, model=model, upc=upc)
    if recon_url:
        recon_line = (
            f"Recon page (the maker's own product page for this "
            f"part, from a site map of the maker's store): "
            f"{recon_url}\n"
        )
        first_step = (
            "Open the recon page first and work from it; only "
            "if it is dead or turns out to be a different "
            "product, fall back to finding the manufacturer's "
            "product page by web search. Work the set until "
            "the referee verifies it or the gaps are honestly "
            "unfillable. Then submit."
        )
    else:
        recon_line = ""
        first_step = (
            "Find the manufacturer's product page first (web search), "
            "open it, and work the set until the referee verifies it "
            "or the gaps are honestly unfillable. Then submit."
        )
    opening = {
        "role": "user",
        "content": (
            f"TARGET: brand={brand!r} part_number={model!r} upc={upc!r}\n"
            f"Library hints (unproven unless status=verified): "
            f"{json.dumps(hints, default=str)[:3000] if hints else 'none'}\n"
            f"{recon_line}"
            f"{first_step}"
        ),
    }
    input_items: list = [opening]
    nudges = 0
    for _step in range(_MAX_STEPS):
        body = ai_service.run_agent_turn(
            db,
            instructions=_DRIVER_INSTRUCTIONS,
            input_items=input_items,
            tools=_TOOLS,
        )
        outputs = [
            item
            for item in (body.get("output") or [])
            if isinstance(item, dict) and item.get("type") == "function_call"
        ]
        if not outputs:
            # A text-only turn used to end the run silently —
            # the traced SBUPM run (2026-11-20) died exactly
            # there, mid-hunt, with work unfinished. Nudge
            # twice before giving up on the driver.
            if nudges >= 2:
                break
            nudges += 1
            input_items.extend(body.get("output") or [])
            input_items.append(
                {
                    "role": "user",
                    "content": (
                        "Continue the hunt: call a tool now, or "
                        "submit your best result. Do not answer "
                        "with a summary."
                    ),
                }
            )
            continue
        input_items.extend(body.get("output") or [])
        submitted_partial = False
        for call in outputs:
            name = call.get("name") or ""
            try:
                args = json.loads(call.get("arguments") or "{}")
            except ValueError:
                args = {}
            handler = _HANDLERS.get(name)
            if handler is None:
                result_text = json.dumps({"error": f"unknown tool {name}"})
            else:
                try:
                    result_text = handler(run, args)
                except Exception as exc:  # noqa: BLE001 — a failed tool is data
                    result_text = json.dumps({"error": str(exc)[:300]})
            if name == "submit":
                try:
                    if json.loads(result_text).get("verdict") == "partial":
                        submitted_partial = True
                except ValueError:
                    pass
            input_items.append(
                {
                    "type": "function_call_output",
                    "call_id": call.get("call_id"),
                    "output": result_text,
                }
            )
        # Round 11: after the first partial submit on a set,
        # the SYSTEM runs the union collectors in code —
        # the traced runs kept ending with true pieces one
        # witness short because the driver spent its steps
        # hunting single pieces instead of unioning the
        # rotating contents. Deterministic gathering is
        # code's job (rounds 4/6/8 pattern): reload the
        # target page for its visible cards and replay its
        # contents data, once per run, then hand the driver
        # the new state of the hunt.
        target_url = None
        if submitted_partial:
            target_url = next(
                (
                    u
                    for u in run._target_origins()
                    if u in run.pages
                ),
                None,
            )
        # Round 29: SYSTEM MEMBERS — when the brand's recipe
        # knows a members page (Snap-on's SET MEMBERS), the
        # loop reads it in code after the first partial
        # submit, the same way it auto-collects contents:
        # the members list is the manufacturer's own contents
        # and gathering it is deterministic work.
        if (
            submitted_partial
            and not run._members_collected
            and recipes.members_url(run.brand, run.model)
        ):
            try:
                out = json.loads(run.tool_collect_members({}))
                if out.get("members_found"):
                    input_items.append(
                        {
                            "role": "user",
                            "content": (
                                "SYSTEM MEMBERS (automatic): the "
                                "manufacturer's set-members page "
                                f"for this set lists "
                                f"{out['members_found']} pieces; "
                                "they are in the system's "
                                "assembly now. Submit again, then "
                                "hunt only the pieces still "
                                "missing."
                            ),
                        }
                    )
            except Exception:  # noqa: BLE001 — a bonus, never a crash
                pass
        # Round 17: a SECOND collection pass is allowed when
        # a later partial verdict carries page-only pieces —
        # the rotating contents serve different slices minutes
        # apart, and a fresh union is exactly the witness
        # those pieces lack (traced run #12: seven true
        # sockets ended P-only while the contents rotated
        # unseen after the single pass).
        p_only_waiting = any(
            _witnesses_of(u.get("reason")) == {"P"}
            for u in (run.verdict or {}).get("unconfirmed") or []
        )
        if (
            submitted_partial
            and run._collect_passes < 2
            and (run._collect_passes == 0 or p_only_waiting)
            and any(
                (p.get("map") or {}).get("stated_piece_count")
                for p in run.pages.values()
            )
        ):
            run._collect_passes += 1
            notes = []
            if target_url:
                try:
                    out = json.loads(run.tool_collect_contents({"url": target_url}))
                    notes.append(
                        f"visible contents cards gathered: "
                        f"{out.get('collected_cards')} of {out.get('stated')}"
                    )
                except Exception:  # noqa: BLE001 — collection is a bonus, never a crash
                    pass
                best_rid, best_count = None, 0
                for rec in run.recordings:
                    if rec.get("origin") not in run._target_origins():
                        continue
                    count = len(_extract_products(rec.get("data")))
                    if count > best_count:
                        best_rid, best_count = rec["rid"], count
                if best_rid:
                    try:
                        out = json.loads(
                            run.tool_collect_pieces({"response_id": best_rid})
                        )
                        notes.append(
                            f"contents data unioned: {out.get('collected')} pieces"
                        )
                    except Exception:  # noqa: BLE001
                        pass
            if notes:
                input_items.append(
                    {
                        "role": "user",
                        "content": (
                            "SYSTEM COLLECTION (automatic): "
                            + "; ".join(notes)
                            + ". The system's assembly now includes "
                            "everything gathered. Submit again, then "
                            "hunt only the pieces still missing."
                        ),
                    }
                )
        # Round 12: SYSTEM HUNT — the pieces the referee
        # just named as data-only (in the set's data, no
        # second witness) get their own pages opened IN
        # CODE. Trace 7 ended with five true pieces stuck
        # exactly there while the driver resubmitted; the
        # hunt is deterministic (search the exact model on
        # the manufacturer's domain, open the result), so
        # code does it, once per run.
        d_only = [
            str(u.get("model"))
            for u in (run.verdict or {}).get("unconfirmed") or []
            if _witnesses_of(u.get("reason")) <= {"D", "d"}
            and _witnesses_of(u.get("reason"))
            and u.get("model")
        ]
        # Round 25: pieces the driver named with NO evidence
        # at all (it read them in a catalog document or a
        # search answer the system never gathered — the
        # 106TMUA shape) get the same hunt: their own pages
        # are the evidence, gathered in code.
        # Round 28: the no-evidence pieces go FIRST. They
        # were named from the set's own documents — the
        # likeliest true members — while the data-only list
        # is mostly related-products noise; traced run #19
        # spent the hunt cap's front half opening
        # contaminant pages and two true pieces never got
        # their turn.
        no_evidence = [
            str(u.get("model"))
            for u in (run.verdict or {}).get("unconfirmed") or []
            if u.get("reason") == "no evidence" and u.get("model")
        ]
        d_only = no_evidence + d_only
        if submitted_partial and d_only and not run._auto_hunted and target_url:
            run._auto_hunted = True
            from urllib.parse import urlparse

            domain = urlparse(target_url).hostname or ""
            assembled = run._assembled_pieces()
            targets = []
            for model in d_only[:8]:
                # Never hunt a fellow set: a candidate whose
                # data-carried name announces a multi-piece
                # set is another product riding the related
                # data (round 13 — SAUPM306V and SETW3B were
                # hunted and confirmed as pieces before this
                # filter; the referee now drops them too).
                cand_name = (
                    assembled.get(norm_model(model)) or {}
                ).get("name") or ""
                if referee._SET_NAME.search(cand_name):
                    continue
                targets.append(model)
            hunted = run.hunt_models(targets, domain, target_url or "")
            if hunted:
                input_items.append(
                    {
                        "role": "user",
                        "content": (
                            "SYSTEM HUNT (automatic): opened the "
                            "own pages of "
                            + ", ".join(hunted)
                            + " — they now have a second witness. "
                            "Submit again."
                        ),
                    }
                )
        # Round 14: SYSTEM PATTERN HUNT — the interior holes
        # of a numbering run (the pieces the rotating contents
        # never served and no data named) get derived from the
        # confirmed models' own pattern and page-checked in
        # code. A candidate counts only if its page is really
        # found; the referee's witnesses still decide.
        verdict_now = run.verdict or {}
        confirmed_keys = {
            norm_model(str(p.get("model") or ""))
            for p in verdict_now.get("confirmed") or []
        }
        stated_now = max(
            [
                (p.get("map") or {}).get("stated_piece_count") or 0
                for p in run.pages.values()
            ]
            or [0]
        )
        if (
            submitted_partial
            and not run._auto_pattern
            and target_url
            and len(confirmed_keys) >= 4
            and stated_now - len(confirmed_keys) >= 2
        ):
            run._auto_pattern = True
            from urllib.parse import urlparse

            domain = urlparse(target_url).hostname or ""
            universe = set(confirmed_keys)
            universe |= set(run._assembled_pieces().keys())
            universe |= set(run.piece_pages.keys())
            candidates = [
                c for c in _pattern_candidates(universe)
                if norm_model(c) not in universe
            ]
            found = run.hunt_models(candidates, domain, target_url or "")
            if found:
                input_items.append(
                    {
                        "role": "user",
                        "content": (
                            "SYSTEM PATTERN HUNT (automatic): the "
                            "numbering run implied "
                            + ", ".join(candidates)
                            + "; their own pages were found for "
                            + ", ".join(found)
                            + " — they are in the assembly now. "
                            "Submit again with the makeup so they "
                            "can be witnessed."
                        ),
                    }
                )
        # Round 23: SYSTEM FAMILY HUNT — one confirmed
        # sibling plus the manufacturer's own size list names
        # the rest of the family (BXP6V + "sizes 3, 6, 12"
        # names BXP3V and BXP12V, which no numbering run and
        # no contents load ever surfaced — traced run #17).
        verdict_now = run.verdict or {}
        confirmed_now = verdict_now.get("confirmed") or []
        if (
            submitted_partial
            and not run._family_hunted
            and target_url
            and len(confirmed_now) >= 6
        ):
            run._family_hunted = True
            from urllib.parse import urlparse

            domain = urlparse(target_url).hostname or ""
            universe = {
                norm_model(str(p.get("model") or "")) for p in confirmed_now
            }
            universe |= set(run._assembled_pieces().keys())
            universe |= set(run.piece_pages.keys())
            candidates = [
                c for c in _family_candidates(
                    confirmed_now, " ".join(run._contents_texts)
                )
                if norm_model(c) not in universe
            ]
            found = run.hunt_models(candidates, domain, target_url or "") if candidates else []
            if found:
                input_items.append(
                    {
                        "role": "user",
                        "content": (
                            "SYSTEM FAMILY HUNT (automatic): the "
                            "manufacturer's size list plus a "
                            "confirmed sibling implied "
                            + ", ".join(candidates)
                            + "; their own pages were found for "
                            + ", ".join(found)
                            + " — they are in the assembly now. "
                            "Submit again."
                        ),
                    }
                )
        if run.verdict and run.verdict.get("status") in ("verified", "not_found"):
            break
        if run.stale_submits >= _MAX_STALE_SUBMITS:
            break
    if run.verdict and run.verdict.get("status") == "not_found":
        return {
            "fields": {},
            "pieces": [],
            "piece_count": None,
            "photos": [],
            "specs": {},
            "warranty_type": None,
            "warranty_months": None,
            "warranty_terms": None,
            "source_name": None,
            "source_url": None,
            "image_url": None,
            "ai_used": True,
            "agent_status": "not_found",
            "agent_gaps": [],
        }
    if run.best is None:
        return None
    proposal, verdict = run.best
    if not verdict["confirmed"] and not (proposal.get("product") or {}).get("name"):
        return None
    return _result_from(run, proposal, verdict)
