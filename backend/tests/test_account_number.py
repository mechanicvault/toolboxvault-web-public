"""Account-number generation (audit C1's neighborhood).

_next_account_number needs Postgres nextval(), so the session is stubbed;
what's verified is the formatting AND that the statement really is the
sequence call (the C1 NameError lived exactly here).

Sheet row 415: the one format is TBV- + the digits, and lookup
canonicalizes by the digit run — the bare digits connect.
"""

from sqlalchemy.dialects import postgresql

from app.modules.core import service


class _StubSession:
    def __init__(self, value: int) -> None:
        self.value = value
        self.statement = None

    def scalar(self, statement):  # noqa: ANN001, ANN202
        self.statement = statement
        return self.value


def test_account_number_format():
    assert service._next_account_number(_StubSession(1)) == "TBV-000001"
    assert service._next_account_number(_StubSession(42)) == "TBV-000042"


def test_account_number_grows_past_six_digits():
    assert service._next_account_number(_StubSession(1234567)) == "TBV-1234567"


def test_account_number_uses_the_sequence():
    stub = _StubSession(7)
    service._next_account_number(stub)
    sql = str(
        stub.statement.compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )
    assert "nextval" in sql
    assert "account_number_seq" in sql


def test_format_is_tbv_for_every_group_set():
    # Row 415: no group segment, ever — one format for all accounts.
    assert service.format_account_number("000123", []) == "TBV-000123"
    assert service.format_account_number("000123", ["mechanic_technician"]) == "TBV-000123"
    assert service.format_account_number(
        "000123",
        ["mechanic_technician", "shop_company", "tool_dealer", "insurance"],
    ) == "TBV-000123"


def test_canonical_lookup_forms():
    canon = service.canonical_account_number
    # The full number, any case.
    assert canon("TBV-003268") == "TBV-003268"
    assert canon("tbv-003268") == "TBV-003268"
    # The bare digits alone connect (Ryan's row-415 example).
    assert canon("003268") == "TBV-003268"
    assert canon("3268") == "TBV-003268"
    # Legacy segmented forms resolve to the same account.
    assert canon("TV-M-003268") == "TBV-003268"
    assert canon("TV-MS-000159") == "TBV-000159"
    assert canon("TV-000482") == "TBV-000482"
    # Noise around the number is fine; no digits is not a number.
    assert canon("  TBV-003268 ") == "TBV-003268"
    assert canon("") is None
    assert canon("   ") is None
    assert canon("TBV-") is None
    assert canon(None) is None


def test_lookup_finds_the_account_by_any_typed_form(db):
    """A stored TBV- number (the post-0128 shape of every row)
    is found by the bare digits, the TBV- form, and even a
    legacy segmented form someone still has written down —
    the digits are the key in every case."""
    import uuid

    from app.modules.core import models

    user = models.User(
        id=uuid.uuid4(),
        account_number="TBV-000777",
        email="legacy@example.com",
        name="Legacy",
        password_hash="not-a-real-hash",
    )
    db.add(user)
    db.commit()

    for typed in ("000777", "777", "TBV-000777", "tbv-000777", "TV-M-000777"):
        found = service.get_user_by_account_number(db, typed)
        assert found is not None and found.id == user.id, typed
    assert service.get_user_by_account_number(db, "000778") is None
    assert service.get_user_by_account_number(db, "no digits") is None


def test_lookup_finds_a_legacy_stored_number_typed_in_full(db):
    """Belt and braces: a row still carrying a legacy stored
    form is found when that exact form is typed (the canonical
    digits lookup runs first; this is the fallback)."""
    import uuid

    from app.modules.core import models

    user = models.User(
        id=uuid.uuid4(),
        account_number="TV-M-000555",
        email="legacy2@example.com",
        name="Legacy Two",
        password_hash="not-a-real-hash",
    )
    db.add(user)
    db.commit()
    found = service.get_user_by_account_number(db, "TV-M-000555")
    assert found is not None and found.id == user.id
    found = service.get_user_by_account_number(db, "tv-m-000555")
    assert found is not None and found.id == user.id
