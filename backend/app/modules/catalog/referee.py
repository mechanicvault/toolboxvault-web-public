"""The referee (lookup rebuild Phase 2, 2026-11-20).

Plain code — no AI — that decides whether a proposed set
record is PROVEN. The agent proposes; the referee disposes.
It is the only thing that can mark a set verified, and it
exists because the pre-rebuild pipeline certified its own
output: the SBUPM246V walk harvested 12 real sockets plus 6
Similar-Products impact wrenches, passed the "half priced"
bar, and wrote the contaminated list into the library as
truth.

Checks (the plan's section 6, with the review amendments):
- count: confirmed pieces must equal the stated count;
- makeup: the described makeup (10 standard 10–19mm, 10
  deep, 3 extensions, 1 adapter) must be filled — but ONLY
  when the extracted groups sum to the stated count; a
  makeup that doesn't add up is ignored (the count check is
  pure code; the makeup extraction is AI-supplied) and the
  record is flagged;
- no cross-sell: a piece that appears in a similar /
  related / recommended section is dropped unless it also
  appears in the contents section;
- own-page proof: where a piece's own page was read, it must
  show the same part number; its price and photo are taken
  from that page;
- brand and fit: a piece of another brand, or a different
  drive size than the set's, is dropped (a 1/2" impact
  wrench cannot belong to a 3/8" socket set);
- duplicates merge by part number;
- photo provenance: a piece's photo counts only when it
  came from the piece's own page or the contents section;
- price sanity is a warning only, never a verdict.

The verdict is verified / partial / conflict, with the exact
gaps named ("4 deep sockets: 13, 15, 17, 18") so the agent
can work on precisely what's missing.
"""

from __future__ import annotations

import re
from collections import Counter

from app.modules.catalog.normalize import norm_model

_SIZE_IN_MODEL_RE = re.compile(r"^[A-Za-z]+?(\d+(?:\.\d+)?)")
_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
_DRIVE_RE = re.compile(r"(\d+)\s*/\s*(\d+)\s*(?:in\b|\")")
_CJK = re.compile(r"[぀-ヿ一-鿿]")

# A product whose own name announces a multi-piece set
# ("30 PIECE ... SET") is a set, not a component piece of
# another set (round 13: the system hunt opened the pages
# of SAUPM306V and SETW3B — other sets riding the target
# page's related data — and their D+P witnesses confirmed
# them as pieces of SBUPM246V).
_SET_NAME = re.compile(r"\b(\d{1,3})\s*(?:pc|piece|pieces)\b[^.]*\bset\b", re.I)

# Round 30: the manufacturer's own name for the product
# states its piece count ("12 Pc. ... Set") — that count
# outranks a page-map card count, which counts every SKU
# a page displays (contents + add-ons + rails).
_NAME_COUNT = re.compile(r"(\d{1,3})[\s-]*(?:pc|pcs|piece|pieces)\b", re.I)


def _squash_brand(value: str) -> str:
    """Brand identity with spacing/punctuation removed.
    Mac's own store prints its brand both as 'Mac Tools'
    and as 'MacTools' on different product pages (live
    trace, 2026-11-21: M9SMMRPT's page says 'MacTools',
    M8SMMRPT's says 'Mac Tools') — a spacing difference
    is not a different brand."""
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def _model_family(key: str) -> str:
    """A part number's family letters (M6SMMRPT ->
    msmmrpt): everything that is not a letter goes
    (norm_model turns a dot into a space — 'm5 5smmrpt'
    must land in the same family as 'm6smmrpt')."""
    return re.sub(r"[^a-z]", "", key)


_FRACTION_RE = re.compile(r"(\d+)\s*/\s*(\d+)")


def _piece_size(piece: dict) -> float | None:
    """The size a piece's part number or name states
    (BUP17M6V -> 17, '19MM DEEP SOCKET' -> 19)."""
    model = str(piece.get("model") or "")
    match = _SIZE_IN_MODEL_RE.match(model)
    if match:
        return float(match.group(1))
    name = str(piece.get("name") or "")
    # Round 24: SAE names state sizes as fractions
    # ('9/16" Flank Drive Socket') — and carry the DRIVE
    # as a fraction too ('1/4" Drive ... 9/16" ...'). The
    # piece's size is the largest fraction in the name;
    # a plain number search read the drive's numerator
    # and every SAE makeup match failed (106TMUA).
    fractions = [
        int(num) / int(den)
        for num, den in _FRACTION_RE.findall(name)
        if int(den)
    ]
    if fractions:
        return max(fractions)
    match = _NUMBER_RE.search(name)
    return float(match.group(0)) if match else None


def _piece_sizes(piece: dict) -> set[float]:
    """Round 25: EVERY size a piece states — its model
    number's digits AND its name's numbers/fractions. SAE
    piece models embed a size CODE, not the size (TMU181A
    is a 9/16" socket): insisting on the model number
    alone made every SAE makeup fit fail. A bounds check
    accepts the piece when ANY stated size fits."""
    sizes: set[float] = set()
    model = str(piece.get("model") or "")
    match = _SIZE_IN_MODEL_RE.match(model)
    if match:
        sizes.add(float(match.group(1)))
    name = str(piece.get("name") or "")
    for num, den in _FRACTION_RE.findall(name):
        if int(den):
            sizes.add(int(num) / int(den))
    number = _NUMBER_RE.search(name)
    if number:
        sizes.add(float(number.group(0)))
    return sizes


def _drive_of(text: str) -> str | None:
    match = _DRIVE_RE.search(text or "")
    if not match:
        return None
    return f"{match.group(1)}/{match.group(2)}"


def _group_keyword(group: dict) -> str:
    """The distinguishing word of a makeup group ('deep',
    'extension', 'adapter', 'standard') — what told this
    group apart from the others in the description."""
    text = f"{group.get('type') or ''}".lower()
    for word in ("deep", "extension", "adapter", "standard", "shallow"):
        if word in text:
            return word
    words = [
        w for w in re.findall(r"[a-z]+", text) if w not in ("socket", "sockets", "piece", "pieces", "set")
    ]
    return words[0] if words else ""


def _num(value) -> float | None:
    """A tolerant number for AI-shaped makeup fields: the
    driver writes sizes as it reads them — 10, "10", "10mm",
    "3/8\\"" — and a bare float()/int() on those strings
    crashed a live submit outright (round 16, traced run
    #11: ValueError '10mm' inside _matches_group; the loop
    swallowed the error and the whole run died silently).
    Fractions read as fractions; anything unparseable is
    None, and callers treat None as 'no usable bound'."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        frac = re.search(r"(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)", value)
        if frac:
            return float(frac.group(1)) / float(frac.group(2))
        plain = re.search(r"\d+(?:\.\d+)?", value)
        if plain:
            return float(plain.group(0))
    return None


CONTENTS_KEYWORDS = (
    "socket", "extension", "adapter", "bit", "wrench",
    "ratchet", "driver", "plier", "hammer", "punch", "chisel",
)

_MODEL_SPLIT_RE = re.compile(r"^([A-Za-z]+)(\d+(?:\.\d+)?)(.*)$")


def _split_model(model: str) -> tuple[str, float, str] | None:
    """(prefix, size, suffix) for a model shaped like
    BUP13M6V — the size is the FIRST digit run."""
    match = _MODEL_SPLIT_RE.match(str(model or ""))
    if not match:
        return None
    return match.group(1).upper(), float(match.group(2)), match.group(3).upper()


def _guard_m_witnesses(
    witness_map: dict[str, set[str]], merged: dict[str, dict]
) -> None:
    """Round 22 (moved from the agent's text-only guard,
    round 21, and widened to EVERY makeup witness): a
    makeup fit — the driver's structured groups or the
    contents sentence — witnesses a SIZE SLOT, not a
    specific SKU. The contents-witnessed pieces (C/D)
    establish the family's model template (prefix + a
    suffix carried by 3+ sizes). An M-dependent candidate
    in a templated family whose suffix is NOT the
    template's is a variant — it loses M. When two
    M-dependent candidates claim the same slot (keyword,
    size, depth), only the template-predicted (or
    contents-witnessed) one keeps M."""
    raw_templates: dict[str, dict[str, set[float]]] = {}
    for key, classes in witness_map.items():
        if not (classes & {"C", "D"}):
            continue
        piece = merged.get(key)
        split = _split_model(str(piece.get("model") or "")) if piece else None
        if split:
            raw_templates.setdefault(split[0], {}).setdefault(
                split[2], set()
            ).add(split[1])
    templates: dict[str, set[str]] = {
        prefix: {s for s, sizes in by_suffix.items() if len(sizes) >= 3}
        for prefix, by_suffix in raw_templates.items()
    }
    templates = {p: s for p, s in templates.items() if s}

    def predicted(key: str) -> bool:
        piece = merged.get(key)
        split = _split_model(str(piece.get("model") or "")) if piece else None
        if not split or split[0] not in templates:
            return False
        return split[2] in templates[split[0]]

    # Round 28: slots ANCHORED by a contents-witnessed
    # (C/D) piece. A makeup fit witnesses a size slot, and
    # a slot the manufacturer's own contents data already
    # fills with one SKU cannot also be filled by a
    # different family's SKU on makeup + an opened page
    # alone (traced run #20: BUPE15M6V, a variant of the
    # true BUP15M6V, confirmed on driver-makeup M + P —
    # the slot competition below never saw it because the
    # C/D holder is not itself M-dependent and so never
    # entered the slot map).
    anchored: dict[tuple, set[str]] = {}
    for key, classes in witness_map.items():
        if not (classes & {"C", "D"}):
            continue
        piece = merged.get(key)
        if piece is None:
            continue
        name = str(piece.get("name") or "").lower()
        keyword = next((k for k in CONTENTS_KEYWORDS if k in name), None)
        slot = (keyword, _piece_size(piece), "deep" in name)
        split = _split_model(str(piece.get("model") or ""))
        anchored.setdefault(slot, set()).add(split[0] if split else "")

    if not templates and not anchored:
        return

    slots: dict[tuple, list[str]] = {}
    for key, classes in witness_map.items():
        if "M" not in classes or classes & {"C", "D"}:
            continue
        piece = merged.get(key)
        if piece is None:
            continue
        split = _split_model(str(piece.get("model") or ""))
        if split and split[0] in templates and not predicted(key):
            classes.discard("M")  # a variant of the set's own family
            continue
        name = str(piece.get("name") or "").lower()
        keyword = next((k for k in CONTENTS_KEYWORDS if k in name), None)
        slot = (keyword, _piece_size(piece), "deep" in name)
        holders = anchored.get(slot)
        if holders and split and split[0] not in holders:
            classes.discard("M")  # the slot is a proven member's, another family's
            continue
        slots.setdefault(slot, []).append(key)
    for keys in slots.values():
        if len(keys) <= 1:
            continue
        winners = [
            k for k in keys
            if predicted(k) or (witness_map.get(k) or set()) & {"C", "D"}
        ]
        if not winners:
            # Round 28: no template names a winner (too few
            # contents-witnessed sizes to form one — traced
            # run #20, where BUP15M6V and its variant
            # BUPE15M6V both rode makeup + opened pages into
            # the confirmed list). Fall back to family
            # support: how many contents-witnessed pieces
            # share each rival's model family. The family
            # the manufacturer's own data vouches for wins
            # the slot; a tie strips everyone — an honest
            # unconfirmed beats a guessed member.
            support: dict[str, int] = {}
            for akey, aclasses in witness_map.items():
                if not (aclasses & {"C", "D"}):
                    continue
                apiece = merged.get(akey)
                asplit = (
                    _split_model(str(apiece.get("model") or ""))
                    if apiece
                    else None
                )
                if asplit:
                    support[asplit[0]] = support.get(asplit[0], 0) + 1

            def _support(key: str) -> int:
                piece = merged.get(key)
                split = (
                    _split_model(str(piece.get("model") or ""))
                    if piece
                    else None
                )
                return support.get(split[0], 0) if split else 0

            best = max((_support(k) for k in keys), default=0)
            if best > 0:
                backed = [k for k in keys if _support(k) == best]
                if len(backed) == 1:
                    winners = backed
            if not winners:
                for key in keys:
                    witness_map[key].discard("M")
                continue
        if winners:
            for key in keys:
                if key not in winners:
                    witness_map[key].discard("M")


def _matches_group(piece: dict, group: dict, keyword: str) -> bool:
    name = f"{piece.get('name') or ''}".lower()
    if keyword == "standard":
        if any(w in name for w in ("deep", "extension", "adapter")):
            return False
    elif keyword and keyword not in name:
        return False
    # Round 28: a lone bound is enforced too. Before, a
    # group carrying only one bound had it silently
    # ignored, so a kind match alone witnessed any size.
    size_from = _num(group.get("size_from"))
    size_to = _num(group.get("size_to"))
    sizes = _piece_sizes(piece)
    if size_from is not None and size_to is not None:
        if not any(size_from <= size <= size_to for size in sizes):
            return False
    elif size_from is not None:
        if not any(size >= size_from for size in sizes):
            return False
    elif size_to is not None:
        if not any(size <= size_to for size in sizes):
            return False
    return True


def _makeup_witnesses(piece: dict, makeup: list[dict]) -> bool:
    """Round 22: does the makeup witness this piece? A
    group discriminates by keyword ('deep', 'extension',
    'standard', ...) or by size bounds; a piece matching
    one is witnessed. A keywordless, boundless group is
    the base bucket ('sockets', 'pieces') — it witnesses
    only the leftovers, and only when the makeup also
    carries at least one discriminating group; a makeup
    made of nothing but a catch-all bucket witnesses
    nothing at all (traced run #16 confirmed an impact
    wrench as a set piece through exactly that hole)."""
    name = str(piece.get("name") or "").lower()
    base_bucket = False
    discriminating = 0
    # Round 28: is this makeup size-aware at all — does
    # any group carry a size bound? It decides the
    # kind-only rule below.
    makeup_has_bounds = any(
        _num(g.get("size_from")) is not None
        or _num(g.get("size_to")) is not None
        for g in makeup
    )
    for group in makeup:
        gtype = str(group.get("type") or "").lower()
        kind = next((k for k in CONTENTS_KEYWORDS if k in gtype), None)
        keyword = _group_keyword(group)
        has_bounds = (
            _num(group.get("size_from")) is not None
            and _num(group.get("size_to")) is not None
        )
        if kind or keyword or has_bounds:
            discriminating += 1
            if kind and kind not in name:
                continue
            # Round 28: inside a size-aware makeup, a
            # kind-only group — no bounds of its own, no
            # modifier beyond the kind word — cannot
            # witness a piece whose size is known. The
            # driver demonstrably had sizes for this set
            # (other groups carry them), so the boundless
            # group asserts nothing about WHICH extensions
            # belong; traced run #20's boundless "impact
            # extension x4" group witnessed a 2" extension
            # the set does not contain, on makeup + its
            # opened page. A wholly boundless makeup (the
            # source stated counts only) still witnesses
            # by kind, and a size-unknown piece may be
            # witnessed either way — nothing contradicts.
            has_any_bound = (
                _num(group.get("size_from")) is not None
                or _num(group.get("size_to")) is not None
            )
            kind_only = not has_any_bound and (
                not keyword or keyword == kind
            )
            if kind_only and makeup_has_bounds and _piece_sizes(piece):
                continue
            if _matches_group(piece, group, keyword):
                return True
        else:
            base_bucket = True
    return base_bucket and discriminating >= 1


def judge(
    proposal: dict,
    *,
    cross_sell_models: set[str] | None = None,
    contents_models: set[str] | None = None,
    contents_images: set[str] | None = None,
    piece_pages: dict[str, dict] | None = None,
    evidence_stated_count: int | None = None,
    membership: dict[str, set[str]] | None = None,
    contents_count: int | None = None,
    contents_complete: bool = False,
) -> dict:
    """Judge one proposal. `piece_pages` maps a normalized
    part number to what its own page showed: {found, msrp,
    image_url, brand, drive}. `evidence_stated_count` is the
    piece count the run's own opened pages stated (titles and
    headings the system read, never the agent's claim): when
    the evidence states a count, the proposal is judged as a
    set of at least that many pieces whatever it claims —
    a set may not verify as a bare product by omitting its
    count (live failure, 2026-11-20: a 10-piece set verified
    with zero pieces). Returns the verdict dict."""
    cross_sell = {norm_model(m) for m in (cross_sell_models or set())}
    contents = {norm_model(m) for m in (contents_models or set())}
    contents_images = contents_images or set()
    piece_pages = piece_pages or {}

    product = proposal.get("product") or {}
    stated = proposal.get("stated_piece_count")
    if evidence_stated_count:
        stated = max(int(stated or 0), int(evidence_stated_count))
    is_set = bool(proposal.get("is_set")) or (stated or 0) >= 2
    set_drive = _drive_of(
        f"{product.get('size') or ''} {product.get('name') or ''}"
    )
    set_brand = str(product.get("brand") or "").strip().lower()

    dropped: list[dict] = []
    unconfirmed: list[dict] = []
    warnings: list[str] = []

    # Duplicates merge first (quantities kept).
    merged: dict[str, dict] = {}
    for raw in proposal.get("pieces") or []:
        key = norm_model(str(raw.get("model") or ""))
        if not key:
            dropped.append({"model": raw.get("model"), "reason": "no part number"})
            continue
        if key in merged:
            merged[key]["qty"] = (merged[key].get("qty") or 1) + (
                raw.get("qty") or 1
            )
            continue
        merged[key] = dict(raw)

    # Round 30/31: a bare accessory line cannot confirm,
    # and a closed manufacturer list states the count. A
    # candidate with no price and no page of its own,
    # whose family is not the set's piece family, is an
    # accessory the page bundles (live traces, 2026-11-21:
    # SRMS12MMPT, the set's socket RAIL, confirmed as a
    # "piece" of SMM12SBRPT — in the brand feed it is a
    # bare line with no name or price, and on the page
    # the assembly dressed it in the sockets' shared
    # name, so a name cannot acquit it; a price or an
    # opened page can — SBUPM's priced BXP extensions
    # are a foreign family and stay, and a bare candidate
    # in the set's own family (M5.5SMMRPT) is untouched).
    accessory_keys: set[str] = set()
    modal_name: str | None = None
    if is_set and len(merged) >= 5:
        profiled = [
            k
            for k, p in merged.items()
            if p.get("msrp") is not None or k in piece_pages
        ]
        if len(profiled) >= 4:
            modal_family, modal_count = Counter(
                _model_family(k) for k in profiled
            ).most_common(1)[0]
            if modal_count >= 3:
                for k in merged:
                    if k not in profiled and _model_family(k) != modal_family:
                        accessory_keys.add(k)
                names = Counter(
                    str(merged[k].get("name") or "").strip()
                    for k in profiled
                    if str(merged[k].get("name") or "").strip()
                )
                if names:
                    modal_name = names.most_common(1)[0][0]
    # Round 31: when the run holds a CLOSED manufacturer
    # list for this set (the brand feed's piece list or a
    # recipe's members page — finite lists, not scraped
    # headings), the list states the count: its length,
    # minus the accessory lines in it that carry no name
    # of their own or only the set's shared blanket name.
    # A distinctly-named line is NOT subtracted — if it
    # is a real piece, the set stays honestly partial.
    # This outranks a scraped heading count (SMM12SBRPT's
    # page headings state 15 for a 12-piece set).
    if contents_count is not None and membership is not None:
        reducible = {
            k
            for k in accessory_keys & contents
            if not str(merged[k].get("name") or "").strip()
            or str(merged[k].get("name") or "").strip() == modal_name
        }
        effective = contents_count - len(reducible)
        # A list may always RAISE the count (it names
        # pieces a heading never mentioned). It may
        # LOWER the count only when the list is known
        # complete — a feed's set list is complete by
        # construction; a parsed members page might have
        # dropped rows, and a short list must never talk
        # a partial run into a verified one.
        if (
            effective >= 2
            and stated != effective
            and (contents_complete or effective > int(stated or 0))
        ):
            warnings.append(
                f"stated count {stated} replaced by the manufacturer's "
                f"own list ({contents_count} lines, {len(reducible)} "
                f"accessory)"
            )
            stated = effective
            is_set = bool(proposal.get("is_set")) or stated >= 2
    # Round 30: the product's own name states its count
    # ("12 Pc.") — a stated count may not EXCEED the
    # count in the name. A page's card count includes
    # rails, add-ons and the set itself (live trace,
    # 2026-11-21: SMM12SBRPT's page stated 15 for a
    # 12-piece set, and a bake-off run verified a false
    # 13 against an evidence-stated 13). The cap only
    # lowers: a smaller stated count (a subset under
    # judgment) is untouched.
    name_count_match = _NAME_COUNT.search(str(product.get("name") or ""))
    if name_count_match and stated:
        name_count = int(name_count_match.group(1))
        if int(stated) > name_count:
            warnings.append(
                f"stated count {stated} capped at the count in the "
                f"product's own name ({name_count})"
            )
            stated = name_count
            is_set = bool(proposal.get("is_set")) or stated >= 2

    # Makeup applicability is decided up front (round 10):
    # the membership rule below needs to know whether the
    # makeup can arbitrate. The makeup itself is applied
    # (gap computation) after the piece loop, as before.
    makeup = proposal.get("makeup") or []
    makeup_applies = False
    if makeup and stated:
        total = sum(int(_num(g.get("qty")) or 0) for g in makeup)
        if total == stated:
            makeup_applies = True
        else:
            warnings.append(
                f"makeup ignored: groups sum to {total}, stated count is {stated}"
            )

    # Round 22: witnesses for every piece are computed up
    # front so the makeup witness can be guarded as a whole
    # (see _guard_m_witnesses) — the loop below reads the
    # guarded map instead of recomputing per piece.
    witness_pre: dict[str, set[str]] = {}
    if membership is not None and is_set:
        for pkey, ppiece in merged.items():
            pw = set(membership.get(pkey) or set())
            if makeup_applies and _makeup_witnesses(ppiece, makeup):
                pw.add("M")
            witness_pre[pkey] = pw
        _guard_m_witnesses(witness_pre, merged)

    confirmed: list[dict] = []
    for key, piece in merged.items():
        model = piece.get("model")
        # Language: a piece name carrying CJK text is a
        # contaminated copy from a foreign-language mirror
        # (live failure, 2026-11-20: katakana glued onto Mac
        # piece names) — dropped, never confirmed.
        if _CJK.search(str(piece.get("name") or "")):
            dropped.append(
                {"model": model, "reason": "name not in English (contaminated copy)"}
            )
            continue
        # No cross-sell: in a similar/related rail and NOT in
        # the contents section -> out, whatever it costs.
        if key in cross_sell and key not in contents:
            dropped.append({"model": model, "reason": "cross-sell section"})
            continue
        if key in accessory_keys:
            dropped.append(
                {
                    "model": model,
                    "reason": "accessory line (no name, price, or page "
                    "of its own; not the set's piece family)",
                }
            )
            continue
        page = piece_pages.get(key)
        # Brand and fit, where the piece's own page told us.
        if page is not None:
            page_brand = str(page.get("brand") or "").strip().lower()
            if (
                page_brand
                and set_brand
                and _squash_brand(page_brand) != _squash_brand(set_brand)
            ):
                dropped.append({"model": model, "reason": "different brand"})
                continue
            page_drive = page.get("drive") or _drive_of(
                f"{page.get('name') or ''} {page.get('size') or ''}"
            )
            if page_drive and set_drive and page_drive != set_drive:
                dropped.append(
                    {"model": model, "reason": "does not fit the set (drive)"}
                )
                continue
            if not page.get("found"):
                unconfirmed.append(
                    {"model": model, "reason": "own page did not confirm it"}
                )
                continue
            # The piece's own page is the authority for its
            # price and photo.
            if page.get("msrp") is not None:
                piece["msrp"] = page["msrp"]
            if page.get("image_url"):
                piece["image_url"] = page["image_url"]
        # Photo provenance: a photo from anywhere but the
        # piece's own page or the contents section doesn't
        # count — the piece stays, the photo goes.
        image = piece.get("image_url")
        if image:
            page_image = (page or {}).get("image_url")
            if image != page_image and image not in contents_images:
                piece["image_url"] = None
                warnings.append(f"{model}: photo dropped (unproven source)")
        # Evidence: a piece with nothing behind it is a guess.
        if not piece.get("evidence"):
            unconfirmed.append({"model": model, "reason": "no evidence"})
            continue
        # Set membership (round 10): evidence proves a piece
        # EXISTS; membership proves it belongs to THIS set.
        # The 2026-11-21 traced runs confirmed the MT4779*
        # similar-products wrenches and two other sets because
        # they rode the product page's own related-products
        # data — real evidence, wrong set. Witness classes:
        # C = in the visible contents cards or the brand
        # feed's set list (the page's printed contents — a
        # sufficient witness alone); D = in the target page's
        # data; P = its own page was opened; M = fits the
        # set's makeup (only when the makeup sums to the
        # stated count). A piece needs C, or any TWO of
        # D/P/M — a single data array is unlabeled (contents,
        # related and recommended payloads look alike), and a
        # lone opened page proves existence, not membership.
        if membership is not None and is_set:
            witnesses = set(witness_pre.get(key) or set())
            # A set is not a piece (round 13): a candidate
            # whose own name — or its opened page's name —
            # announces a multi-piece set is another product,
            # not a component of this one, unless the visible
            # contents list itself carries it (a genuine
            # sub-set line item keeps its C witness pardon).
            if "C" not in witnesses and (
                _SET_NAME.search(str(piece.get("name") or ""))
                or (page and _SET_NAME.search(str(page.get("name") or "")))
            ):
                dropped.append(
                    {
                        "model": model,
                        "reason": "its name shows a set, not a piece of this set",
                    }
                )
                continue
            # Witness classes (round 15): C = the visible
            # contents list or the brand feed's own set list;
            # D = a data array that overlaps the visible
            # contents (the set's own contents data); d = any
            # other data array on the page (related-products
            # data rides the same page — traced run #10
            # confirmed six MT4779* impact wrenches as pieces
            # on d + their hunted pages); P = the piece's own
            # page was opened; M = fits the stated makeup.
            # Confirm on C, on D, or on M plus a REAL second
            # witness (C, D or P). d+P — the contamination
            # channel — never confirms, and neither does
            # M+d: traced run #16 confirmed an impact wrench
            # on a makeup fit plus related-products data.
            strong = (
                "C" in witnesses
                or "D" in witnesses
                or ("M" in witnesses and bool(witnesses & {"C", "D", "P"}))
            )
            if not strong:
                seen = "/".join(sorted(witnesses)) if witnesses else "no run source"
                unconfirmed.append(
                    {
                        "model": model,
                        "reason": f"no set-membership witness (seen only in: {seen})",
                        # A candidate carrying a strong witness
                        # (contents data, or a makeup fit) is a
                        # plausible member — it blocks a verified
                        # verdict. Pure weak noise the system
                        # gathered itself (related data and/or an
                        # opened page, nothing else) is recorded
                        # but does not block (round 15: the
                        # refused MT9999 in the hunt test was
                        # flipping an otherwise-complete set to
                        # partial forever).
                        "blocking": bool(witnesses & {"C", "D", "M"}),
                    }
                )
                continue
        confirmed.append(piece)

    gaps: list[str] = []
    status = "verified"

    # Language: the catalog is English. A product name or
    # brand in a non-English script means the evidence came
    # from a foreign-language mirror, not the manufacturer's
    # English page (live failure, 2026-11-20: a Mac set
    # recorded entirely in Japanese). Never verified.
    if _CJK.search(str(product.get("name") or "")) or _CJK.search(
        str(product.get("brand") or "")
    ):
        gaps.append(
            "the product name/brand is not in English — find the "
            "manufacturer's English page"
        )

    # Makeup — applied only when the groups add up to the
    # stated count (decided before the piece loop, above).
    # Round 28: makeup shortfalls collect separately. The
    # makeup is the driver's own reading of the contents
    # prose — when the witnessed piece list is complete
    # and count-exact, a disagreement with the driver's
    # size groups is advisory, not a veto (the SETW3B
    # trace: exactly the 3 true wrenches, contents-
    # witnessed, stamped partial because the driver had
    # built two size groups out of torque numbers).
    makeup_gaps: list[str] = []
    if makeup_applies:
        used: set[str] = set()
        for group in makeup:
            keyword = _group_keyword(group)
            need = int(_num(group.get("qty")) or 0)
            filled = []
            for piece in confirmed:
                key = norm_model(str(piece.get("model") or ""))
                if key in used:
                    continue
                if _matches_group(piece, group, keyword):
                    filled.append(piece)
                    used.add(key)
                    if len(filled) >= need:
                        break
            if len(filled) < need:
                missing_sizes = []
                bound_from = _num(group.get("size_from"))
                bound_to = _num(group.get("size_to"))
                if bound_from is not None and bound_to is not None:
                    have = {
                        _piece_size(p)
                        for p in filled
                    }
                    step = 1.0
                    size = bound_from
                    while size <= bound_to:
                        if size not in have:
                            missing_sizes.append(
                                str(int(size)) if size == int(size) else str(size)
                            )
                        size += step
                label = group.get("type") or keyword or "pieces"
                gap = f"{need - len(filled)} x {label}"
                if missing_sizes:
                    gap += f" (sizes: {', '.join(missing_sizes)})"
                makeup_gaps.append(gap)

    # Count — pure code, always applies to a set.
    if is_set:
        if stated is None:
            status = "partial"
            gaps.append("the set's stated piece count was never found")
        elif len(confirmed) != stated:
            status = "partial"
            gaps.append(
                f"{len(confirmed)} of {stated} pieces confirmed"
            )
    if gaps:
        status = "partial"
    blocking_unconfirmed = [
        u for u in unconfirmed if u.get("blocking", True)
    ]
    if blocking_unconfirmed and status == "verified":
        status = "partial"
        gaps.append(f"{len(blocking_unconfirmed)} piece(s) unconfirmed")

    # Round 28: makeup shortfalls land as gaps only when
    # the verdict is already partial (they are the
    # driver's next-step guidance there); on an otherwise
    # verified verdict they are warnings.
    if makeup_gaps:
        if status == "verified":
            warnings.extend(
                f"makeup note: {gap}" for gap in makeup_gaps
            )
        else:
            gaps.extend(makeup_gaps)

    # Price sanity — a warning only, never a verdict.
    set_price = product.get("msrp")
    if set_price:
        total = sum(
            float(p.get("msrp") or 0) * (p.get("qty") or 1) for p in confirmed
        )
        if confirmed and total < 0.8 * float(set_price):
            warnings.append(
                f"piece prices sum to {total:.2f}, under 80% of the set price"
            )

    if proposal.get("source_conflict"):
        status = "conflict"

    return {
        "status": status,
        "confirmed": confirmed,
        "dropped": dropped,
        "unconfirmed": unconfirmed,
        "gaps": gaps,
        "warnings": warnings,
        "makeup_applied": makeup_applies,
    }
