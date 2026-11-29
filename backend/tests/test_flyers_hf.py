"""Row 378: the Harbor Freight coupon book — listing parser,
scrape walk (expiry filter, dedupe, order), the compiled
PDF (valid, paged, deterministic), and the resolver seam."""
import io
from datetime import date

import pytest
from PIL import Image

from app.modules.catalog import manuals
from app.modules.flyers import hf_coupons as hf
from app.modules.flyers import render, resolvers

TODAY = date(2026, 11, 25)
BASE = "https://go.harborfreight.com/category/coupons/"

ARTICLE = """
<article id="post-{pid}" class="post category-coupons">
  <div class="post-image">
    <a href="{url}"><img data-orig-file="{img}" src="{img}" /></a>
  </div>
  <h2 class="entry-title" itemprop="headline"><a href="{url}"
    rel="bookmark">{title}</a></h2>
  <div class="entry-summary"><p class="coupon-detail">
    <span class='c{code}'>Code {code} &middot;</span> Exp. {exp}
    <span class='save'><a href="/save-coupon?pid={pid}">Save</a></span>
  </p></div>
</article>
"""


def article(pid, title, code, exp, img="https://hftcdn.b-cdn.net/x.png"):
    return ARTICLE.format(
        pid=pid,
        url=f"https://go.harborfreight.com/coupons/2026/11/{pid}-1/",
        img=img,
        title=title,
        code=code,
        exp=exp,
    )


def test_parse_listing_page_reads_every_field():
    page = (
        article(101, "40% Off All BRAUN Lighting", "100000000", "11/30/2026")
        + article(102, "HFT Super Glue Gel, 3-Pack for $1", "21696256",
                  "12/02/2026")
        # no expiry line -> skipped, never guessed at
        + article(103, "Mystery Coupon", "12345678", "")
    )
    coupons = hf.parse_listing_page(page)
    assert [c.pid for c in coupons] == ["101", "102"]
    braun, glue = coupons
    assert braun.generic_code is True
    assert braun.expiry == date(2026, 11, 30)
    assert braun.price_line == "40% OFF"
    assert glue.generic_code is False
    assert glue.code == "21696256"
    assert glue.price_line == "$1"
    assert glue.image_url.endswith("x.png")


def test_scrape_filters_expired_dedupes_and_orders(monkeypatch):
    page1 = (
        article(201, "Later Coupon", "100000000", "12/03/2026")
        + article(202, "Expired Coupon", "100000000", "11/20/2026")
        + article(203, "Sooner Coupon", "100000000", "11/26/2026")
    )
    page2 = article(201, "Later Coupon", "100000000", "12/03/2026")
    pages = {BASE: page1, BASE + "page/2/": page2, BASE + "page/3/": ""}
    monkeypatch.setattr(
        manuals, "_fetch_text", lambda url, timeout=30: pages.get(url, "")
    )
    coupons = hf.scrape_coupons(BASE, TODAY)
    assert [c.pid for c in coupons] == ["203", "201"]  # expiry order, no dupe


def _tiny_jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (120, 160), (200, 60, 20)).save(out, "JPEG")
    return out.getvalue()


def _coupon(i, expiry):
    return hf.Coupon(
        pid=str(i),
        title=f"Test Coupon {i} for ${i}.99",
        detail_url="https://go.harborfreight.com/coupons/x/",
        image_url=f"https://hftcdn.b-cdn.net/{i}.png",
        code="100000000" if i % 2 else "21696256",
        expiry=expiry,
    )


def test_build_pdf_is_valid_paged_and_deterministic(monkeypatch):
    monkeypatch.setattr(
        manuals, "_download", lambda url: (_tiny_jpeg(), "image/jpeg")
    )
    coupons = [_coupon(i, date(2026, 11, 30)) for i in range(1, 14)]
    first = hf.build_pdf(coupons, TODAY)
    second = hf.build_pdf(coupons, TODAY)
    assert first[:5] == b"%PDF-"
    assert render.pdf_page_count(first) == 2  # 12 per page + 1
    assert first == second  # same set in, same bytes out


def test_resolver_none_when_no_current_coupons(monkeypatch):
    monkeypatch.setattr(hf, "scrape_coupons", lambda url, today: [])
    assert resolvers._resolve_harbor_freight(BASE, TODAY) is None


def test_resolver_compiles_quietly(monkeypatch):
    coupon = _coupon(1, date(2026, 11, 30))
    monkeypatch.setattr(hf, "scrape_coupons", lambda url, today: [coupon])
    monkeypatch.setattr(hf, "build_pdf", lambda coupons, today: b"%PDF-fake")
    resolved = resolvers._resolve_harbor_freight(BASE, TODAY)
    assert resolved is not None
    assert resolved.data == b"%PDF-fake"
    assert resolved.label == "Current Coupons"
    assert resolved.notify is False
    # and the host dispatch reaches it
    monkeypatch.setattr(
        resolvers, "_resolve_harbor_freight", lambda url, today: resolved
    )
    assert resolvers.resolve_official_flyer(BASE, TODAY) is resolved


@pytest.mark.parametrize(
    "title,expected",
    [
        ("FRANKLIN Moving Blanket for $4.79", "$4.79"),
        ("50% Off All HARDY Gloves", "50% OFF"),
        ("Free With Any Purchase", ""),
    ],
)
def test_price_line(title, expected):
    coupon = hf.Coupon(
        pid="1", title=title, detail_url="", image_url="",
        code="", expiry=TODAY,
    )
    assert coupon.price_line == expected


def test_cornwell_downloads_without_the_browser_ua(monkeypatch):
    """Row 380: Cornwell's CDN 403s the download seam's
    browser user-agent; its resolver must ask for the plain
    client signature instead."""
    calls = []

    def fake_download(url, user_agent=None):
        calls.append((url, user_agent))
        if "December2026" in url:
            raise RuntimeError("HTTP 403")
        return b"%PDF-" + b"x" * 100, "application/pdf"

    monkeypatch.setattr(manuals, "_download", fake_download)
    resolved = resolvers._resolve_cornwell(date(2026, 12, 15))
    assert resolved is not None
    assert calls, "resolver never downloaded"
    assert all(ua == "" for _url, ua in calls)
    # The fake refuses December's file and serves November's,
    # so the month walk must have stepped back exactly once.
    assert resolved.label == "November 2026 Flyer"
