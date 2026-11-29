"""Brand navigation recipes (round 29, Ryan's program
2026-11-21).

A recipe holds NAVIGATION knowledge only: where a brand's
own pages live and how its set-contents pages are addressed.
No facts live here — every fact a lookup reports is read
live from a page the system opened and judged by the
referee, exactly like any other source. A recipe only tells
the system where to look, the way a person who knows the
site would.

Snap-on (probed live 2026-11-21): a set's own page on
shop.snapon.com carries a "Set Members" button; the list
behind it lives at /product-members/members/<SKU> and
prints every member row — model, name, price, photo, and
the piece's own page. A single piece's page carries a
"Sets" button naming the sets it belongs to (the route is
/product-sets/sets/<SKU>/<Type>, the Type read from the
product's own record — that direction feeds the
piece-of-a-set ask, sheet row 217). Foreign mirrors of the
store (snapon.com.vn served a VND price for a US part in
the 106TMUA traces) are not the manufacturer's ground and
witness nothing.
"""

from __future__ import annotations

import re
from urllib.parse import quote

from app.modules.catalog.normalize import norm_brand

# One recipe per brand, keyed by the norm_brand form.
# Row 241 (owner-directed 2026-11-21): the "domains" lists
# also drive the manufacturer-first search — the grounded
# walk searches the maker's own site for the part BEFORE
# the general web search, and the agent's instructions send
# it there first too. A brand earns an entry when its
# official domain is known for certain; a wrong domain
# would only waste one filtered search (the walk keeps
# just the citations that truly sit on the domain, and the
# general search always runs after), never a fact.
_RECIPES: dict[str, dict] = {
    "snap on": {
        "domains": ("snapon.com",),
        "members_url": (
            "https://shop.snapon.com/product-members/members/{model}"
        ),
    },
    # Blue-Point is Snap-on's own line, sold on the same store.
    "blue point": {"domains": ("snapon.com",)},
    "matco": {"domains": ("matcotools.com",)},
    "mac": {"domains": ("mactools.com",)},
    "cornwell": {"domains": ("cornwelltools.com",)},
    "milwaukee": {"domains": ("milwaukeetool.com",)},
    "dewalt": {"domains": ("dewalt.com",)},
    "gearwrench": {"domains": ("gearwrench.com",)},
    "klein": {"domains": ("kleintools.com",)},
    "knipex": {"domains": ("knipex.com",)},
    "craftsman": {"domains": ("craftsman.com",)},
    "tekton": {"domains": ("tekton.com",)},
    "stanley": {"domains": ("stanleytools.com",)},
    "proto": {"domains": ("protoindustrial.com",)},
    "harbor freight": {"domains": ("harborfreight.com",)},
    "icon": {"domains": ("harborfreight.com",)},
    "makita": {"domains": ("makitatools.com",)},
    "bosch": {"domains": ("boschtools.com",)},
    "fluke": {"domains": ("fluke.com",)},
    "otc": {"domains": ("otctools.com",)},
    "lisle": {"domains": ("lislecorp.com",)},
    "sk": {"domains": ("sktools.com",)},
    "wright": {"domains": ("wrighttool.com",)},
    "sunex": {"domains": ("sunextools.com",)},
    "grey pneumatic": {"domains": ("greypneumatic.com",)},
    "astro pneumatic": {"domains": ("astrotools.com",)},
    "ingersoll rand": {"domains": ("ingersollrand.com",)},
}


def recipe_for(brand: str) -> dict | None:
    return _RECIPES.get(norm_brand(brand))


def members_url(brand: str, model: str) -> str | None:
    """The set-contents (members) page for one model, when
    the brand's recipe knows one."""
    recipe = recipe_for(brand)
    if not recipe or not model:
        return None
    template = recipe.get("members_url")
    if not template:
        return None
    return template.format(model=quote(str(model).strip(), safe=""))


def official_domains(brand: str) -> tuple[str, ...]:
    """The brand's own registrable domains — the ground a
    piece page must stand on to witness membership."""
    recipe = recipe_for(brand)
    if not recipe:
        return ()
    return tuple(recipe.get("domains") or ())


_MEMBER_ITEM_RE = re.compile(
    r'<li class="sets-members-item">(.*?)</li>', re.S
)
_MEMBER_LINK_RE = re.compile(r'href="(/product/[^"]+)"')
_MEMBER_NAME_RE = re.compile(r"<h3><span>(.*?)</span></h3>", re.S)
_MEMBER_SKU_RE = re.compile(r'<p class="item-sku">([^<]+)</p>')
_MEMBER_PRICE_RE = re.compile(
    r'<p class="item-price">\$([0-9][0-9,]*\.?[0-9]*)</p>'
)
_MEMBER_IMG_RE = re.compile(r'<img src="([^"]+)"')


def parse_members(html: str) -> list[dict]:
    """The member rows of a Snap-on SET MEMBERS page, read
    from the rows the page itself prints (shape captured
    live 2026-11-21: an li.sets-members-item carrying the
    piece's link, photo, h3 name, item-sku and item-price).
    A row's model is its printed item-sku, never the URL;
    rows without a sku are skipped."""
    members = []
    for block in _MEMBER_ITEM_RE.findall(html or ""):
        sku = _MEMBER_SKU_RE.search(block)
        if not sku:
            continue
        name_m = _MEMBER_NAME_RE.search(block)
        price_m = _MEMBER_PRICE_RE.search(block)
        img_m = _MEMBER_IMG_RE.search(block)
        link_m = _MEMBER_LINK_RE.search(block)
        msrp = None
        if price_m:
            try:
                msrp = float(price_m.group(1).replace(",", ""))
            except ValueError:
                msrp = None
        members.append(
            {
                "model": sku.group(1).strip(),
                "name": name_m.group(1).strip() if name_m else None,
                "msrp": msrp,
                "image_url": (
                    img_m.group(1).replace("&amp;", "&") if img_m else None
                ),
                "url": (
                    "https://shop.snapon.com" + link_m.group(1)
                    if link_m
                    else None
                ),
            }
        )
    return members
