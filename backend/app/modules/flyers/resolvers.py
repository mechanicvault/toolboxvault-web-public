"""Publisher flyer resolvers (sheet row 315, Ryan 2026-11-23).

Some publishers don't serve their monthly flyer as a PDF at a
stable address — the flyer lives behind a landing page or a
viewer whose file address changes every edition. A resolver
turns the company's platform-kept official link (a landing
page) into the CURRENT edition's direct PDF address, so the
daily official pull (service._run_official_pulls) can fetch
and post it like any direct link.

Every hop is validated against the publisher's own hosts
before it is fetched, page reads go through the catalog
module's text-fetch seam (browser UA, failure reads as an
empty page), and the PDF itself is still downloaded by the
caller through the guarded download — a resolver only ever
returns an address (plus, for Cornwell, the bytes its probe
already had to fetch to know the edition exists).

Mac Tools: the official link is Mac's own Catalogs and Flyers
page. It links the current monthly flyer viewer
(mactoolsflyer<N>us<YYYY>.mydigitalpublication.com, issue id
in the query); the viewer's own preloader JSON names the
edition and carries the PDF address on the publisher's CDN.

Cornwell: the official link is the current month's viewer
(corporate.cornwelltools.com/Publications/<MonthYYYY>/). The
PDF sits at a predictable sibling address
(Publications/<MonthYYYY>/files/<MonthYYYY>.pdf); the walk
tries this month first, then steps back until an edition
answers, so a not-yet-posted month never breaks the pull.

Harbor Freight (row 378): no flyer exists — the official link
is the coupon listing on the publisher's promo blog
(go.harborfreight.com), and the resolver compiles the current
coupon book itself (flyers/hf_coupons.py), returning the PDF
bytes like Cornwell's probe does. The book changes most days,
so it posts without the new-edition announcement.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlparse

from app.modules.catalog import manuals


@dataclass
class ResolvedFlyer:
    pdf_url: str
    label: str = ""
    # Bytes already in hand when reaching the address required
    # fetching the file itself (Cornwell's month probe); the
    # caller uses them instead of downloading a second time.
    data: bytes | None = None
    # Whether a fresh edition of this flyer announces itself.
    # Monthly editions do; Harbor Freight's coupon book is a
    # rolling compilation that changes most days, so it posts
    # quietly (row 378).
    notify: bool = True


_MAC_PAGE_HOSTS = {"www.mactools.com", "mactools.com"}
_MAC_VIEWER_RE = re.compile(
    r"https://(mactoolsflyer\d+us\d+)\.mydigitalpublication\.com"
    r"/publication/\?i=(\d+)"
)
_PDF_URL_RE = re.compile(r"https?:[^\"' ]+?\.pdf")
_ISSUE_NAME_RE = re.compile(r'"issue_name"\s*:\s*"([^"]+)"')

_CORNWELL_HOST = "corporate.cornwelltools.com"


def _resolve_mac(page_url: str) -> ResolvedFlyer | None:
    html = manuals._fetch_text(page_url)
    if not html:
        return None
    match = _MAC_VIEWER_RE.search(html)
    if not match:
        return None
    subdomain, issue_id = match.group(1), match.group(2)
    preloader = manuals._fetch_text(
        f"https://{subdomain}.mydigitalpublication.com"
        f"/publication/preloader.php?id_issue=-{issue_id}&out=json"
    )
    if not preloader:
        return None
    pdf_url = ""
    for candidate in _PDF_URL_RE.findall(preloader):
        candidate = candidate.replace("\\/", "/")
        if urlparse(candidate).hostname == "cdn.coverstand.com":
            pdf_url = candidate
            break
    if not pdf_url:
        return None
    label = ""
    name_match = _ISSUE_NAME_RE.search(preloader)
    if name_match:
        # "MacTools Flyer 12 US 2026" — the brand is the spot's
        # own name already; the label carries the edition.
        label = name_match.group(1).replace("MacTools ", "").strip()
    return ResolvedFlyer(pdf_url=pdf_url, label=label)


def _shift_month(year: int, month: int, offset: int) -> tuple[int, int]:
    index = (year * 12 + (month - 1)) + offset
    return index // 12, index % 12 + 1


def _resolve_cornwell(today: date) -> ResolvedFlyer | None:
    for offset in (0, -1, -2):
        year, month = _shift_month(today.year, today.month, offset)
        segment = f"{calendar.month_name[month]}{year}"
        url = (
            f"https://{_CORNWELL_HOST}/Publications/{segment}"
            f"/files/{segment}.pdf"
        )
        try:
            # Row 380: Cornwell's CDN 403s the seam's browser
            # user-agent while answering the plain client
            # signature (probed on production 2026-11-25:
            # browser UA -> 403, no UA header -> 200).
            data, _content_type = manuals._download(url, user_agent="")
        except Exception:  # noqa: BLE001 — an unposted month just steps back
            continue
        if data[:5] == b"%PDF-":
            return ResolvedFlyer(
                pdf_url=url,
                label=f"{calendar.month_name[month]} {year} Flyer",
                data=data,
            )
    return None


_HF_HOST = "go.harborfreight.com"


def _resolve_harbor_freight(official_url: str, today: date) -> ResolvedFlyer | None:
    """Harbor Freight issues no flyer (row 378): its official
    link is the coupon listing on its promo blog, and the
    "edition" is the coupon book compiled from it by
    hf_coupons. No current coupons reads as no resolution —
    the pull then fails honestly and retries tomorrow (a
    zero-coupon day means the listing changed shape)."""
    from app.modules.flyers import hf_coupons

    coupons = hf_coupons.scrape_coupons(official_url, today)
    if not coupons:
        return None
    return ResolvedFlyer(
        pdf_url=official_url,
        label="Current Coupons",
        data=hf_coupons.build_pdf(coupons, today),
        notify=False,
    )


def resolve_official_flyer(
    official_url: str, today: date
) -> ResolvedFlyer | None:
    """Resolve a landing-page official link to the current
    flyer PDF. None means no resolver covers this address (the
    caller treats the link itself as the PDF address, the
    long-standing behavior for direct links) — or resolution
    failed, in which case the caller's direct attempt fails
    the same pull honestly and it is retried tomorrow."""
    host = urlparse(official_url).hostname or ""
    if host in _MAC_PAGE_HOSTS:
        return _resolve_mac(official_url)
    if host == _CORNWELL_HOST:
        return _resolve_cornwell(today)
    if host == _HF_HOST:
        return _resolve_harbor_freight(official_url, today)
    return None
