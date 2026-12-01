"""Publisher flyer resolvers (sheet row 315, Ryan 2026-11-23):
the monthly Mac Tools and Cornwell flyers live behind landing
pages, not at stable PDF addresses. The daily official pull
resolves each landing page to the current edition's PDF —
Mac through its Catalogs and Flyers page and the viewer's
preloader JSON, Cornwell by walking its predictable
Publications/<MonthYYYY> addresses back from this month —
posts it under the company's spot with the edition's label,
and rolls an unchanged edition's window forward so a monthly
flyer stays current for exactly as long as it is the current
edition.
"""

import io
import uuid
from datetime import date, timedelta

import pytest

from app.core import storage as storage_module
from app.modules.dealers import models as dealer_models
from app.modules.flyers import models as flyer_models
from app.modules.flyers import resolvers
from app.modules.flyers import service as flyer_service

TODAY = date.today()


def _pdf_bytes(pages=1):
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument.new()
    for _ in range(pages):
        doc.new_page(612, 792)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


class _FakeStorage:
    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def put_bytes(self, key, data, content_type):
        self.objects[key] = bytes(data)
        return storage_module.StoredObject(
            key=key, size_bytes=len(data), content_type=content_type
        )

    def fetch(self, key):
        if key not in self.objects:
            raise storage_module.ObjectNotFound(key)
        return self.objects[key]

    def head(self, key):
        if key not in self.objects:
            raise storage_module.ObjectNotFound(key)
        return storage_module.StoredObject(
            key=key, size_bytes=len(self.objects[key]), content_type=""
        )

    def delete(self, key):
        self.objects.pop(key, None)

    def presigned_put_url(self, key, content_type, expires_in=900):
        return f"https://files.test/put/{key}"

    def presigned_get_url(self, key, expires_in=3600):
        return f"https://files.test/get/{key}"


@pytest.fixture()
def fake_storage(monkeypatch):
    fake = _FakeStorage()
    for name in (
        "put_bytes",
        "fetch",
        "head",
        "delete",
        "presigned_put_url",
        "presigned_get_url",
    ):
        monkeypatch.setattr(storage_module.storage, name, getattr(fake, name))
    return fake


def _official_company(db, url, name):
    row = dealer_models.DealerCompany(
        id=uuid.uuid4(),
        owner_id=None,
        name=name,
        is_directory=True,
        official_flyer_url=url,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


_MAC_PAGE = """
<html><body>
<a href="https://mactoolsholidayflyer26us.mydigitalpublication.com/publication/?i=871552">Holiday</a>
<a href="https://mactoolsflyer12us2026.mydigitalpublication.com/publication/?i=870500&p=1&view=issueViewer">Monthly flyer</a>
</body></html>
"""

_MAC_PRELOADER = (
    '{"preload":{"@attributes":{'
    '"issue_name":"MacTools Flyer 12 US 2026",'
    '"pdf":"https:\\/\\/cdn.coverstand.com\\/68600\\/870500'
    '\\/4b9c6539e30d6acb44837991dfd3fc3c724873b7.1.pdf"}}}'
)

_MAC_PDF_URL = (
    "https://cdn.coverstand.com/68600/870500/"
    "4b9c6539e30d6acb44837991dfd3fc3c724873b7.1.pdf"
)


def test_mac_landing_page_resolves_and_posts(db, fake_storage, monkeypatch):
    from app.modules.catalog import manuals

    _official_company(
        db, "https://www.mactools.com/pages/catalog-flyers", "Mac Tools"
    )

    def fake_fetch_text(url):
        if "preloader.php" in url:
            assert "id_issue=-870500" in url
            return _MAC_PRELOADER
        assert url == "https://www.mactools.com/pages/catalog-flyers"
        return _MAC_PAGE

    downloads = []

    def fake_download(url, user_agent=None):
        downloads.append(url)
        return _pdf_bytes(), "application/pdf"

    monkeypatch.setattr(manuals, "_fetch_text", fake_fetch_text)
    monkeypatch.setattr(manuals, "_download", fake_download)
    summary = flyer_service.run_standing_pulls(db, today=TODAY)
    assert "official links: 1 posted" in summary
    assert downloads == [_MAC_PDF_URL]
    flyer = db.query(flyer_models.Flyer).one()
    assert flyer.origin_url == _MAC_PDF_URL
    assert flyer.label == "Flyer 12 US 2026"
    assert flyer.page_count == 1


def test_mac_page_without_a_flyer_link_fails_the_pull(
    db, fake_storage, monkeypatch
):
    from app.modules.catalog import manuals

    _official_company(
        db, "https://www.mactools.com/pages/catalog-flyers", "Mac Tools"
    )
    monkeypatch.setattr(manuals, "_fetch_text", lambda url: "<html></html>")
    monkeypatch.setattr(
        manuals, "_download", lambda url: (b"<html></html>", "text/html")
    )
    summary = flyer_service.run_standing_pulls(db, today=TODAY)
    assert "official links: 0 posted, 0 unchanged, 1 failed" in summary
    assert db.query(flyer_models.Flyer).count() == 0


def test_cornwell_walks_back_to_the_posted_month(
    db, fake_storage, monkeypatch
):
    import calendar

    from app.modules.catalog import manuals

    _official_company(
        db,
        "https://corporate.cornwelltools.com/Publications/"
        "November2026/index.html",
        "Cornwell Quality Tools",
    )
    prev_year, prev_month = resolvers._shift_month(TODAY.year, TODAY.month, -1)
    prev_segment = f"{calendar.month_name[prev_month]}{prev_year}"
    expected_url = (
        "https://corporate.cornwelltools.com/Publications/"
        f"{prev_segment}/files/{prev_segment}.pdf"
    )
    calls = []

    # Row 380 gave _download a user_agent kwarg (Cornwell's
    # probe passes ""); the fake takes it too — a one-arg
    # fake TypeErrors inside the resolver, which reads as
    # "month unposted" and the walk-back silently never
    # lands (nightly-gate catch, 2026-11-26).
    def fake_download(url, user_agent=None):
        calls.append(url)
        if url == expected_url:
            return _pdf_bytes(pages=2), "application/pdf"
        raise manuals.ManualError("404")

    monkeypatch.setattr(manuals, "_download", fake_download)
    summary = flyer_service.run_standing_pulls(db, today=TODAY)
    assert "official links: 1 posted" in summary
    # The winning month's bytes came from the probe itself —
    # the file was downloaded exactly once.
    assert calls.count(expected_url) == 1
    flyer = db.query(flyer_models.Flyer).one()
    assert flyer.origin_url == expected_url
    assert flyer.label == f"{calendar.month_name[prev_month]} {prev_year} Flyer"
    assert flyer.page_count == 2


def test_unchanged_official_flyer_rolls_its_window_forward(
    db, fake_storage, monkeypatch
):
    """A monthly edition must not lapse mid-month: while the
    publisher serves the same bytes, each daily pull extends
    the posted flyer's end by another week."""
    from app.modules.catalog import manuals

    _official_company(db, "https://mac.example/flyer.pdf", "Mac Tools")
    # The served bytes must be byte-stable across both pulls:
    # _pdf_bytes() embeds pdfium's per-second creation stamp,
    # so regenerating per call makes an "unchanged" flyer hash
    # differently whenever the two pulls straddle a second
    # boundary (nightly-gate flake, 2026-11-30). A real
    # publisher's unchanged file is byte-identical; serve one
    # generated payload for both pulls.
    payload = _pdf_bytes()
    monkeypatch.setattr(
        manuals, "_download", lambda url: (payload, "application/pdf")
    )
    summary = flyer_service.run_standing_pulls(db, today=TODAY)
    assert "official links: 1 posted" in summary
    flyer = db.query(flyer_models.Flyer).one()
    assert flyer.ends_on == TODAY + timedelta(days=6)

    later = TODAY + timedelta(days=20)
    summary = flyer_service.run_standing_pulls(db, today=later)
    assert "official links: 0 posted, 1 unchanged" in summary
    assert db.query(flyer_models.Flyer).count() == 1
    db.refresh(flyer)
    assert flyer.ends_on == later + timedelta(days=6)


def test_resolver_leaves_other_addresses_alone():
    assert (
        resolvers.resolve_official_flyer("https://example.com/x.pdf", TODAY)
        is None
    )
