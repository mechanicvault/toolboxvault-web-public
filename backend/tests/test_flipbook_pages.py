"""Flipbook page endpoint (sheet row 224, 2026-11-21): an
attached PDF's pages render as JPEGs for the in-page
flipbook reader, owner-scoped like every other attachment
path — the record resolves through the attachments
service, the key must be one of that record's own PDF
attachments, and the page count rides the X-Page-Count
header so the reader can show its position."""

import io
import uuid

import pytest
from PIL import Image

from app.core import storage as storage_module
from app.modules.core import models as core_models
from tests.conftest import auth_headers

MECHANIC = "mechanic_technician"


def _make_user(db, account_number, email):
    user = core_models.User(
        id=uuid.uuid4(),
        account_number=account_number,
        email=email,
        name="Flipbook User",
        password_hash="not-a-real-hash",
        account_types=[MECHANIC],
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture()
def owner(db):
    return _make_user(db, "TV-M-000401", "flip-owner@example.com")


@pytest.fixture()
def other(db):
    return _make_user(db, "TV-M-000402", "flip-other@example.com")


def _two_page_pdf() -> bytes:
    first = Image.new("RGB", (612, 792), "white")
    second = Image.new("RGB", (612, 792), "lightgrey")
    out = io.BytesIO()
    first.save(out, "PDF", save_all=True, append_images=[second])
    return out.getvalue()


def _create_tool(client, user):
    resp = client.post(
        "/api/inventory", json={"name": "Torque wrench"}, headers=auth_headers(user)
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _attach_pdf(client, user, tool_id, monkeypatch, pdf_bytes):
    monkeypatch.setattr(
        storage_module.storage,
        "presigned_put_url",
        lambda key, content_type, expires_in=900: f"https://files.test/{key}",
    )
    resp = client.post(
        f"/api/inventory/{tool_id}/upload-url",
        json={
            "filename": "manual.pdf",
            "content_type": "application/pdf",
            "kind": "manual",
            "size_bytes": len(pdf_bytes),
        },
        headers=auth_headers(user),
    )
    assert resp.status_code == 200, resp.text
    key = resp.json()["key"]
    monkeypatch.setattr(
        storage_module.storage,
        "head",
        lambda k: storage_module.StoredObject(
            key=k, size_bytes=len(pdf_bytes), content_type="application/pdf"
        ),
    )
    monkeypatch.setattr(
        storage_module.storage,
        "fetch_prefix",
        lambda k, length=512: pdf_bytes[:length],
    )
    attached = client.post(
        f"/api/inventory/{tool_id}/attachments",
        json={"key": key, "filename": "manual.pdf"},
        headers=auth_headers(user),
    )
    assert attached.status_code == 200, attached.text
    monkeypatch.setattr(storage_module.storage, "fetch", lambda k: pdf_bytes)
    return key


def test_pdf_page_renders_with_count_header(client, owner, monkeypatch):
    tool = _create_tool(client, owner)
    key = _attach_pdf(client, owner, tool["id"], monkeypatch, _two_page_pdf())
    resp = client.get(
        f"/api/inventory/{tool['id']}/attachments/pdf-page",
        params={"key": key, "page": 1},
        headers=auth_headers(owner),
    )
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "image/jpeg"
    assert resp.headers["x-page-count"] == "2"
    assert resp.content[:2] == b"\xff\xd8"  # JPEG magic
    page2 = client.get(
        f"/api/inventory/{tool['id']}/attachments/pdf-page",
        params={"key": key, "page": 2},
        headers=auth_headers(owner),
    )
    assert page2.status_code == 200, page2.text


def test_pdf_page_out_of_range_and_wrong_owner(client, owner, other, monkeypatch):
    tool = _create_tool(client, owner)
    key = _attach_pdf(client, owner, tool["id"], monkeypatch, _two_page_pdf())
    resp = client.get(
        f"/api/inventory/{tool['id']}/attachments/pdf-page",
        params={"key": key, "page": 3},
        headers=auth_headers(owner),
    )
    assert resp.status_code == 422, resp.text
    foreign = client.get(
        f"/api/inventory/{tool['id']}/attachments/pdf-page",
        params={"key": key, "page": 1},
        headers=auth_headers(other),
    )
    assert foreign.status_code == 404, foreign.text
    unknown_key = client.get(
        f"/api/inventory/{tool['id']}/attachments/pdf-page",
        params={"key": f"{owner.id}/tools/{tool['id']}/manual/nope.pdf", "page": 1},
        headers=auth_headers(owner),
    )
    assert unknown_key.status_code == 422, unknown_key.text
