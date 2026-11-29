"""Row 364 (Ryan, 2026-11-25): a bug report may carry ONE
photo that shows the problem.

Pins:
- the upload ticket refuses non-image types and oversize
  declarations, and stages under the caller's own prefix;
- a post created with a staged photo key lands with the
  photo under the post's own key, and every read face
  carries its signed URL;
- the staged bytes are verified (namespace + real image
  type): another user's key and a non-image payload are
  refused and the post never lands;
- a post without a photo reads photo_url=None;
- a removed post's photo never leaves (photo_url=None);
- the account-deletion tombstone clears the photo too.
"""

import uuid

import pytest

from app.core import storage as storage_module
from app.modules.core import models as core_models
from app.modules.feedback import service
from tests.conftest import auth_headers

MECHANIC = "mechanic_technician"

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


class _FakeStorage:
    """Dict-backed stand-in for the object store."""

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


def _make_user(db, account_number, email, name):
    user = core_models.User(
        id=uuid.uuid4(),
        account_number=account_number,
        email=email,
        name=name,
        username=name,
        username_key="".join(
            ch for ch in (name + email).lower() if ch.isalnum()
        )[:32],
        password_hash="not-a-real-hash",
        account_types=[MECHANIC],
        role="user",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture()
def poster(db):
    return _make_user(db, "TV-M-364001", "poster364@test.dev", "Poster364")


@pytest.fixture()
def other(db):
    return _make_user(db, "TV-M-364002", "other364@test.dev", "Other364")


def _ticket(client, user, **kw):
    body = {"filename": "shot.png", "content_type": "image/png",
            "size_bytes": len(PNG_BYTES)}
    body.update(kw)
    return client.post(
        "/api/feedback/uploads/photo-url",
        json=body,
        headers=auth_headers(user),
    )


def _stage(client, fake_storage, user, data=PNG_BYTES, **kw):
    resp = _ticket(client, user, **kw)
    assert resp.status_code == 200, resp.text
    key = resp.json()["key"]
    fake_storage.objects[key] = data
    return key


def _post(client, user, **kw):
    body = {"board": "bug", "title": "It broke",
            "body": "Steps to reproduce…", "urgency": "medium"}
    body.update(kw)
    return client.post(
        "/api/feedback/posts", json=body, headers=auth_headers(user)
    )


def test_ticket_refuses_non_image_and_oversize(client, poster, fake_storage):
    bad_type = _ticket(client, poster, content_type="application/pdf")
    assert bad_type.status_code == 422
    big = _ticket(client, poster, size_bytes=11 * 1024 * 1024)
    assert big.status_code == 422


def test_post_with_photo_carries_signed_url_everywhere(
    client, db, poster, other, fake_storage
):
    key = _stage(client, fake_storage, poster)
    assert key.startswith(f"feedback-staging/{poster.id}/")
    created = _post(client, poster, photo_key=key)
    assert created.status_code == 201, created.text
    post = created.json()
    assert post["photo_url"] == (
        f"https://files.test/get/feedback/{post['id']}/photo.png"
    )
    # The bytes moved to the post's own key.
    assert fake_storage.objects[f"feedback/{post['id']}/photo.png"] == PNG_BYTES
    # Board list + detail reads (another member) carry it too.
    rows = client.get(
        "/api/feedback/boards/bug", headers=auth_headers(other)
    ).json()
    assert rows[0]["photo_url"] == post["photo_url"]
    detail = client.get(
        f"/api/feedback/posts/{post['id']}", headers=auth_headers(other)
    ).json()
    assert detail["photo_url"] == post["photo_url"]


def test_post_without_photo_reads_null(client, poster, fake_storage):
    created = _post(client, poster)
    assert created.status_code == 201
    assert created.json()["photo_url"] is None


def test_foreign_staging_key_is_refused_and_post_never_lands(
    client, db, poster, other, fake_storage
):
    key = _stage(client, fake_storage, other)
    refused = _post(client, poster, photo_key=key)
    assert refused.status_code == 422
    rows = client.get(
        "/api/feedback/boards/bug", headers=auth_headers(poster)
    ).json()
    assert rows == []


def test_non_image_bytes_are_refused(client, poster, fake_storage):
    key = _stage(client, fake_storage, poster, data=b"not an image at all")
    refused = _post(client, poster, photo_key=key)
    assert refused.status_code == 422


def test_removed_post_photo_never_leaves(client, db, poster, fake_storage):
    key = _stage(client, fake_storage, poster)
    post = _post(client, poster, photo_key=key).json()
    removed = client.delete(
        f"/api/feedback/posts/{post['id']}", headers=auth_headers(poster)
    )
    assert removed.status_code == 200, removed.text
    assert removed.json()["photo_url"] is None


def test_tombstone_clears_the_photo(client, db, poster, fake_storage):
    key = _stage(client, fake_storage, poster)
    post = _post(client, poster, photo_key=key).json()
    service.tombstone_author(db, poster.id)
    db.commit()
    detail = client.get(
        f"/api/feedback/posts/{post['id']}", headers=auth_headers(poster)
    ).json()
    assert detail["photo_url"] is None
