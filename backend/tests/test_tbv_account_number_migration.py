"""Migration 0128 (every account number becomes TBV- + digits,
sheet row 415).

Runs the migration's real upgrade()/downgrade() against a
hand-built users table holding every legacy shape production
carried at 0127 (verified from the live table: TV-999999,
TV-M-999999, TV-MS-999999) plus a multi-group and an
already-TBV row, and pins:

- upgrade rewrites every number to TBV- + its OWN digits
  (digits never change — they are the connect key people
  have already shared);
- an already-TBV number is untouched;
- downgrade recomputes the legacy segmented form from the
  account's stored account_types;
- the chain links 0128 -> 0127.
"""

import importlib.util
import json
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

_MIGRATION_PATH = (
    Path(__file__).resolve().parent.parent
    / "alembic"
    / "versions"
    / "0128_users_tbv_account_numbers.py"
)

_ROWS = [
    ("u-bare", "TV-000482", []),
    ("u-mech", "TV-M-000480", ["mechanic_technician"]),
    ("u-ms", "TV-MS-000159", ["mechanic_technician", "shop_company"]),
    (
        "u-all",
        "TV-MSDI-000777",
        ["mechanic_technician", "shop_company", "tool_dealer", "insurance"],
    ),
    ("u-done", "TBV-000901", ["tool_dealer"]),
]


def _load_migration():
    spec = importlib.util.spec_from_file_location(
        "migration_0128_users_tbv_account_numbers", _MIGRATION_PATH
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as conn:
        conn.execute(
            sa.text(
                "CREATE TABLE users ("
                " id CHAR(36) PRIMARY KEY,"
                " email VARCHAR(255) NOT NULL,"
                " account_number VARCHAR(16) NOT NULL UNIQUE,"
                " account_types JSON NOT NULL DEFAULT '[]'"
                ")"
            )
        )
        for user_id, number, types in _ROWS:
            conn.execute(
                sa.text(
                    "INSERT INTO users (id, email, account_number,"
                    " account_types) VALUES (:id, :email, :number, :types)"
                ),
                {
                    "id": user_id,
                    "email": f"{user_id}@example.com",
                    "number": number,
                    "types": json.dumps(types),
                },
            )
    return engine


def _run(engine, fn) -> None:
    ctx = MigrationContext.configure(engine.connect())
    with Operations.context(ctx):
        fn()


def _numbers(engine) -> dict:
    with engine.connect() as conn:
        rows = conn.execute(
            sa.text("SELECT id, account_number FROM users")
        ).fetchall()
    return dict(rows)


def test_migration_chains_off_0127():
    migration = _load_migration()
    assert migration.revision == "0128_users_tbv_account_numbers"
    assert migration.down_revision == "0127_claims_no_number"


def test_upgrade_rewrites_to_tbv_keeping_digits():
    migration = _load_migration()
    engine = _engine()
    _run(engine, migration.upgrade)
    assert _numbers(engine) == {
        "u-bare": "TBV-000482",
        "u-mech": "TBV-000480",
        "u-ms": "TBV-000159",
        "u-all": "TBV-000777",
        "u-done": "TBV-000901",
    }


def test_downgrade_recomputes_the_legacy_segments():
    migration = _load_migration()
    engine = _engine()
    _run(engine, migration.upgrade)
    _run(engine, migration.downgrade)
    numbers = _numbers(engine)
    assert numbers["u-bare"] == "TV-000482"
    assert numbers["u-mech"] == "TV-M-000480"
    assert numbers["u-ms"] == "TV-MS-000159"
    assert numbers["u-all"] == "TV-MSDI-000777"
    # The already-TBV row downgrades to its group-derived legacy
    # form (its pre-0128 form was TBV- by construction of this
    # fixture; production rows all carried TV- forms).
    assert numbers["u-done"] == "TV-D-000901"
