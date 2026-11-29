"""Brand navigation recipes (round 29): the Snap-on
members page address and the reader for the member rows
the page prints. Fixtures are the real row markup captured
from shop.snapon.com on 2026-11-21 — never invented shapes.
"""

from app.modules.catalog import recipes

_MEMBERS_HTML = """
<ul>
<li class="sets-members-item"><a href="/product/supplemental/3-8&quot;-Drive-6-Point-Metric-14-mm-Flank-Drive-Shallow-Socket/FSM141"><div class="grid-row no-gutter full-width list-item-wrapper"><div class="product-for-list"><div class="image"><img src="https://snap-on-products-hr.imgix.net/FSM141.jpg?w=180&amp;h=180&amp;auto=format&amp;fit=clamp"></div><div class="text"><h3><span>3/8" Drive 6-Point Metric 14 mm Flank Drive® Shallow Socket</span></h3><div class="sku-price-container"><p class="item-sku">FSM141</p><p class="item-price">$24.05</p></div></div></div></div></a></li>
<li class="sets-members-item"><a href="/product/supplemental/3-8&quot;-Drive-6-Point-Metric-8-mm-Flank-Drive-Shallow-Socket/FSM81"><div class="grid-row no-gutter full-width list-item-wrapper"><div class="product-for-list"><div class="image"><img src="https://snap-on-products-hr.imgix.net/FSM81.jpg?w=180&amp;h=180&amp;auto=format&amp;fit=clamp"></div><div class="text"><h3><span>3/8" Drive 6-Point Metric 8 mm Flank Drive® Shallow Socket</span></h3><div class="sku-price-container"><p class="item-sku">FSM81</p><p class="item-price">$22.40</p></div></div></div></div></a></li>
<li class="sets-members-item"><div class="product-for-list"><div class="text"><h3><span>ROW WITHOUT A SKU</span></h3></div></div></li>
</ul>
"""


def test_members_url_is_the_short_route():
    assert recipes.members_url("Snap-on", "212FSMY") == (
        "https://shop.snapon.com/product-members/members/212FSMY"
    )
    assert recipes.members_url("Snap-on", "106TMUA") == (
        "https://shop.snapon.com/product-members/members/106TMUA"
    )


def test_members_url_only_for_recipe_brands():
    assert recipes.members_url("Matco Tools", "SBUPM246V") is None
    assert recipes.members_url("Mac Tools", "SMDM106TR") is None
    assert recipes.official_domains("Snap-on") == ("snapon.com",)
    # Row 241: Matco HAS an official domain now (it drives the
    # manufacturer-first search) but still no members page —
    # domains and members templates are separate knowledge.
    assert recipes.official_domains("Matco Tools") == ("matcotools.com",)
    assert recipes.official_domains("Acme Tools") == ()


def test_parse_members_reads_the_printed_rows():
    members = recipes.parse_members(_MEMBERS_HTML)
    # The sku-less row is skipped; the two real rows read
    # exactly as printed — model from the item-sku, never
    # the URL.
    assert [m["model"] for m in members] == ["FSM141", "FSM81"]
    assert members[0]["msrp"] == 24.05
    assert members[1]["msrp"] == 22.40
    assert "14 mm" in members[0]["name"]
    assert members[1]["image_url"].startswith(
        "https://snap-on-products-hr.imgix.net/FSM81.jpg"
    )
    assert "&amp;" not in (members[1]["image_url"] or "")
    assert members[1]["url"].endswith("/FSM81")
