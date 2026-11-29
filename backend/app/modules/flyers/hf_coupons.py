"""Harbor Freight coupon book (sheet row 378, Ryan 2026-11-25).

Harbor Freight no longer issues a flyer — it publishes its
current coupons as a simple listing on its promo blog
(go.harborfreight.com/category/coupons/). This module reads
that listing (plain server-rendered HTML, read through the
catalog module's text-fetch seam), keeps the coupons still
in date, and compiles them into a flyer-style PDF that posts
through the ordinary official-flyer pull (resolvers.py) as
Harbor Freight's current flyer.

Each listing card carries everything the book needs: the
coupon graphic itself (the publisher's own coupon image),
the title (the offer, usually with its price or percent),
a coupon code and an expiration date. The placeholder code
100000000 is the publisher's generic campaign code — those
coupons apply at the register in store and carry no code to
print (verified on the coupon's own detail page: "Discount
applied at the register. Valid in-store only."). Real codes
print as a code chip on the card.

The PDF is a pure function of the coupon set: same set in,
same bytes out (the creation date is derived from the set,
never the clock), so the pull's content-hash dedupe treats
an unchanged book as unchanged — no daily re-posts, and the
posted copy's window rolls forward like any official flyer.
"""

from __future__ import annotations

import hashlib
import html as html_lib
import io
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timezone

from PIL import Image

from app.modules.catalog import manuals

GENERIC_CODE = "100000000"
MAX_PAGES = 20

_ARTICLE_RE = re.compile(r'<article id="post-(\d+)".*?</article>', re.S)
_TITLE_RE = re.compile(
    r'class="entry-title"[^>]*><a href="([^"]+)"[^>]*>(.*?)</a>', re.S
)
_IMG_RE = re.compile(r'data-orig-file="([^"]+)"')
_IMG_FALLBACK_RE = re.compile(r'<img[^>]+src="([^"]+)"')
_CODE_RE = re.compile(r"Code\s+(\d+)")
_EXPIRY_RE = re.compile(r"Exp\.\s*(\d{1,2})/(\d{1,2})/(\d{4})")
_TAG_RE = re.compile(r"<[^>]+>")
_PRICE_FOR_RE = re.compile(r"for\s+\$([\d,]+(?:\.\d{2})?)", re.I)
_PRICE_ANY_RE = re.compile(r"\$([\d,]+(?:\.\d{2})?)")
_PERCENT_RE = re.compile(r"(\d+)%\s*Off", re.I)


@dataclass(frozen=True)
class Coupon:
    pid: str
    title: str
    detail_url: str
    image_url: str
    code: str
    expiry: date

    @property
    def generic_code(self) -> bool:
        return self.code == GENERIC_CODE

    @property
    def price_line(self) -> str:
        """The scannable price, when the title states one
        plainly: "… for $4.79" / "$1" / "40% Off …"."""
        match = _PRICE_FOR_RE.search(self.title) or _PRICE_ANY_RE.search(
            self.title
        )
        if match:
            return f"${match.group(1)}"
        match = _PERCENT_RE.search(self.title)
        if match:
            return f"{match.group(1)}% OFF"
        return ""


def parse_listing_page(page_html: str) -> list[Coupon]:
    """One listing page → its coupons (unfiltered). The blog's
    markup is machine-regular; a block missing its title,
    image or expiry is skipped, never guessed at."""
    coupons: list[Coupon] = []
    for pid, block in (
        (m.group(1), m.group(0)) for m in _ARTICLE_RE.finditer(page_html)
    ):
        title_m = _TITLE_RE.search(block)
        img_m = _IMG_RE.search(block) or _IMG_FALLBACK_RE.search(block)
        exp_m = _EXPIRY_RE.search(block)
        if not title_m or not img_m or not exp_m:
            continue
        title = html_lib.unescape(_TAG_RE.sub("", title_m.group(2))).strip()
        title = re.sub(r"\s+", " ", title)
        code_m = _CODE_RE.search(block)
        try:
            expiry = date(
                int(exp_m.group(3)), int(exp_m.group(1)), int(exp_m.group(2))
            )
        except ValueError:
            continue
        coupons.append(
            Coupon(
                pid=pid,
                title=title,
                detail_url=title_m.group(1),
                image_url=img_m.group(1),
                code=code_m.group(1) if code_m else "",
                expiry=expiry,
            )
        )
    return coupons


def scrape_coupons(base_url: str, today: date) -> list[Coupon]:
    """Walk the listing (page 1 at the base address, then
    page/N/) until a page adds nobody new. Keeps coupons whose
    expiration date is today or later, deduped by post id,
    ordered soonest-expiring first, then by title — the order
    the book prints in."""
    seen: dict[str, Coupon] = {}
    for page_no in range(1, MAX_PAGES + 1):
        url = base_url if page_no == 1 else f"{base_url}page/{page_no}/"
        page_html = manuals._fetch_text(url)
        if not page_html:
            break
        fresh = [c for c in parse_listing_page(page_html) if c.pid not in seen]
        if not fresh:
            break
        for coupon in fresh:
            seen[coupon.pid] = coupon
    current = [c for c in seen.values() if c.expiry >= today]
    current.sort(key=lambda c: (c.expiry, c.title.lower()))
    return current


def _jpeg_bytes(raw: bytes, max_w: int = 280, quality: int = 68) -> bytes | None:
    """Any coupon image → a compact RGB JPEG (the book embeds
    hundreds; a modest downscale + JPEG keeps the whole book
    comfortably under the flyer size cap while the graphic
    stays legible at card size and under the reader's zoom)."""
    try:
        with Image.open(io.BytesIO(raw)) as img:
            rgb = img.convert("RGB")
            if rgb.width > max_w:
                rgb = rgb.resize(
                    (max_w, round(rgb.height * max_w / rgb.width)),
                    Image.LANCZOS,
                )
            out = io.BytesIO()
            rgb.save(out, "JPEG", quality=quality)
            return out.getvalue()
    except Exception:  # noqa: BLE001 — one bad image never sinks the book
        return None


def _fetch_images(
    coupons: list[Coupon], max_w: int = 280, quality: int = 68
) -> dict[str, bytes]:
    """Coupon graphics, fetched in a small parallel pool (the
    book carries hundreds; sequential fetches would take
    minutes). A failed graphic is simply absent — its card
    renders with a blank box."""
    from concurrent.futures import ThreadPoolExecutor

    urls = list(dict.fromkeys(c.image_url for c in coupons if c.image_url))

    def one(url: str) -> tuple[str, bytes | None]:
        try:
            raw, _ct = manuals._download(url)
        except Exception:  # noqa: BLE001
            return url, None
        return url, _jpeg_bytes(raw, max_w, quality)

    images: dict[str, bytes] = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for url, jpeg in pool.map(one, urls):
            if jpeg:
                images[url] = jpeg
    return images


_SAFE_MAP = str.maketrans(
    {
        "–": "-",
        "—": "-",
        "‘": "'",
        "’": "'",
        "“": '"',
        "”": '"',
        "…": "...",
        "™": "",
        " ": " ",
    }
)


def _safe(text: str) -> str:
    """The book prints with the core latin-1 fonts: fold the
    typographic characters tool titles love (dashes, curly
    quotes, the trademark sign) to their latin-1 shapes."""
    return text.translate(_SAFE_MAP).encode("latin-1", "replace").decode("latin-1")


# ---- The book -------------------------------------------------

_ORANGE = (249, 99, 2)
_CHARCOAL = (30, 30, 32)
_INK = (26, 26, 26)
_GRAY = (110, 110, 110)
_BORDER = (216, 216, 216)
_CHIP_BG = (242, 242, 242)
_RED = (178, 34, 34)

_PAGE_W, _PAGE_H = 612.0, 792.0  # Letter
_MARGIN = 30.0
_GUTTER = 10.0
_COLS, _ROWS = 3, 4
_FOOTER_Y = 766.0


def _fit_lines(pdf, text: str, width: float, max_lines: int) -> list[str]:
    """Word-wrap to the card width; overflow is ellipsized on
    the last line, never spilled."""
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip()
        if current and pdf.get_string_width(trial) > width:
            lines.append(current)
            current = word
        else:
            current = trial
    if current:
        lines.append(current)
    if len(lines) <= max_lines:
        return lines
    lines = lines[:max_lines]
    last = lines[-1]
    while last and pdf.get_string_width(last + "...") > width:
        last = last[:-1].rstrip()
    # A cut that lands right after "for" / a dash reads as a
    # typo when the price prints on its own line below anyway.
    for tail in (" for", " -", ","):
        if last.endswith(tail):
            last = last[: -len(tail)].rstrip()
            break
    lines[-1] = last + "..."
    return lines


def build_pdf(coupons: list[Coupon], today: date) -> bytes:
    """Compile the coupon book. Deterministic per coupon set:
    the metadata creation date is the set's own latest expiry,
    so an unchanged set hashes unchanged in the pull. If a
    book ever crowds the flyer size cap, it is rebuilt once
    with smaller graphics rather than fail the pull."""
    data = _render_book(coupons, _fetch_images(coupons), today)
    if len(data) > 23 * 1024 * 1024:
        data = _render_book(
            coupons, _fetch_images(coupons, max_w=230, quality=54), today
        )
    return data


def _render_book(
    coupons: list[Coupon], images: dict[str, bytes], today: date
) -> bytes:
    from fpdf import FPDF
    first_exp = coupons[0].expiry if coupons else today
    last_exp = coupons[-1].expiry if coupons else today
    span = (
        f"Exp. {first_exp.strftime('%b %-d')} - "
        f"{last_exp.strftime('%b %-d, %Y')}"
    )

    class Book(FPDF):
        first_page = True

        def header(self) -> None:
            if self.first_page:
                self.set_fill_color(*_CHARCOAL)
                self.rect(0, 0, _PAGE_W, 74, "F")
                self.set_fill_color(*_ORANGE)
                self.rect(0, 74, _PAGE_W, 4, "F")
                self.set_xy(_MARGIN, 18)
                self.set_font("helvetica", "B", 25)
                self.set_text_color(255, 255, 255)
                self.cell(300, 26, "HARBOR FREIGHT", new_x="END")
                self.set_font("helvetica", "B", 13)
                self.set_text_color(*_ORANGE)
                self.cell(
                    _PAGE_W - _MARGIN - self.get_x(), 26,
                    "CURRENT COUPONS", align="R",
                )
                self.set_xy(_MARGIN, 50)
                self.set_font("helvetica", "", 10)
                self.set_text_color(225, 225, 225)
                self.cell(
                    0, 12,
                    f"{len(coupons)} coupons  ·  {span}  ·  "
                    "Every card shows its own expiration date",
                )
                self.first_page = False
                self.set_y(88)
            else:
                self.set_xy(_MARGIN, 16)
                self.set_font("helvetica", "B", 11)
                self.set_text_color(*_CHARCOAL)
                self.cell(200, 12, "HARBOR FREIGHT")
                self.set_font("helvetica", "", 9)
                self.set_text_color(*_GRAY)
                self.cell(
                    _PAGE_W - _MARGIN - self.get_x(), 12,
                    "Current Coupons", align="R",
                )
                self.set_draw_color(*_ORANGE)
                self.set_line_width(1.6)
                self.line(_MARGIN, 32, _PAGE_W - _MARGIN, 32)
                self.set_y(40)

        def footer(self) -> None:
            self.set_y(-22)
            self.set_font("helvetica", "", 7.5)
            self.set_text_color(*_GRAY)
            self.cell(
                0, 10,
                _safe(
                    "Compiled by Toolbox Vault from Harbor Freight's "
                    "published coupons (go.harborfreight.com) — see "
                    "harborfreight.com for full terms."
                    f"   ·   Page {self.page_no()} of {{nb}}"
                ),
                align="C",
            )

    pdf = Book(orientation="P", unit="pt", format="Letter")
    pdf.set_margins(_MARGIN, 0, _MARGIN)
    pdf.set_auto_page_break(False)
    pdf.set_title("Harbor Freight - Current Coupons")
    pdf.set_author("Toolbox Vault")
    pdf.set_creation_date(
        datetime.combine(last_exp, time.min, tzinfo=timezone.utc)
    )

    card_w = (_PAGE_W - 2 * _MARGIN - (_COLS - 1) * _GUTTER) / _COLS
    per_page = _COLS * _ROWS
    if not coupons:
        pdf.add_page()  # a book with no pages is not a PDF
    for start in range(0, len(coupons), per_page):
        pdf.add_page()
        grid_top = pdf.get_y()
        grid_h = _FOOTER_Y - 8 - grid_top
        card_h = (grid_h - (_ROWS - 1) * _GUTTER) / _ROWS
        for slot, coupon in enumerate(coupons[start : start + per_page]):
            row, col = divmod(slot, _COLS)
            x = _MARGIN + col * (card_w + _GUTTER)
            y = grid_top + row * (card_h + _GUTTER)
            _draw_card(pdf, coupon, images.get(coupon.image_url),
                       x, y, card_w, card_h, today)
    return bytes(pdf.output())


def _draw_card(pdf, coupon: Coupon, jpeg: bytes | None,
               x: float, y: float, w: float, h: float,
               today: date) -> None:
    pdf.set_draw_color(*_BORDER)
    pdf.set_line_width(0.75)
    pdf.set_fill_color(255, 255, 255)
    pdf.rect(x, y, w, h, "DF")

    # Coupon graphic, fitted into the top box.
    box_h = h * 0.52
    if jpeg:
        with Image.open(io.BytesIO(jpeg)) as img:
            iw, ih = img.size
        scale = min((w - 16) / iw, (box_h - 8) / ih)
        dw, dh = iw * scale, ih * scale
        pdf.image(io.BytesIO(jpeg), x + (w - dw) / 2,
                  y + 4 + (box_h - 8 - dh) / 2, dw, dh)
    else:
        pdf.set_fill_color(*_CHIP_BG)
        pdf.rect(x + 8, y + 4, w - 16, box_h - 8, "F")

    text_x = x + 8
    text_w = w - 16
    ty = y + box_h + 2
    pdf.set_xy(text_x, ty)
    pdf.set_font("helvetica", "B", 9.5)
    pdf.set_text_color(*_INK)
    for line in _fit_lines(pdf, _safe(coupon.title), text_w, 2):
        pdf.set_xy(text_x, ty)
        pdf.cell(text_w, 11, line)
        ty += 11
    if coupon.price_line:
        pdf.set_xy(text_x, ty + 1)
        pdf.set_font("helvetica", "B", 11)
        pdf.set_text_color(*_ORANGE)
        pdf.cell(text_w, 12, coupon.price_line)
        ty += 13

    # Bottom row: code (or register note) left, expiry right.
    # The note is short on purpose: the two ends of this row
    # must never meet in the middle.
    by = y + h - 15
    pdf.set_font("courier", "B", 8.5)
    if coupon.generic_code:
        pdf.set_xy(text_x, by)
        pdf.set_font("helvetica", "", 7.5)
        pdf.set_text_color(*_GRAY)
        pdf.cell(text_w * 0.5, 10, "In-store only")
    elif coupon.code:
        label = f"CODE {coupon.code}"
        chip_w = pdf.get_string_width(label) + 10
        pdf.set_fill_color(*_CHIP_BG)
        pdf.rect(text_x, by - 1, chip_w, 12, "F")
        pdf.set_xy(text_x + 5, by)
        pdf.set_text_color(*_INK)
        pdf.cell(chip_w - 10, 10, label)
    pdf.set_font("helvetica", "B", 8.5)
    if coupon.expiry == today:
        pdf.set_text_color(*_RED)
        exp_label = "EXPIRES TODAY"
    elif (coupon.expiry - today).days <= 3:
        pdf.set_text_color(*_ORANGE)
        exp_label = f"Exp. {coupon.expiry.strftime('%-m/%-d/%Y')}"
    else:
        pdf.set_text_color(*_GRAY)
        exp_label = f"Exp. {coupon.expiry.strftime('%-m/%-d/%Y')}"
    pdf.set_xy(x + w - 8 - pdf.get_string_width(exp_label), by)
    pdf.cell(pdf.get_string_width(exp_label), 10, exp_label)


def digest(coupons: list[Coupon]) -> str:
    """Stable fingerprint of a coupon set (diagnostics/tests;
    the pull dedupes on the built PDF's own hash)."""
    h = hashlib.sha256()
    for c in coupons:
        h.update(f"{c.pid}|{c.code}|{c.expiry}|{c.title}\n".encode())
    return h.hexdigest()
