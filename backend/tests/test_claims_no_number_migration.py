"""Migration 0127 (claims carry no number, sheet row 414).

Runs the migration's real upgrade()/downgrade() against a
hand-built PRE-0127 claims table (the number columns and
the uq_claims_owner_year_kind_seq constraint exactly as
production had them at 0126, verified from the live \\d)
and pins:

- upgrade drops claim_number / claim_year / number_seq
  and the unique constraint;
- a claim row written before the migration survives it
  with its facts intact;
- downgrade restores the columns (empty numbers) and
  the constraint;
- the chain links 0127 -> 0126.
"""

import importlib.util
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
    / "0127_claims_no_number.py"
)


def _load_migration():
    spec = importlib.util.spec_from_file_location(
        "migration_0127_claims_no_number", _MIGRATION_PATH
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pre_0127_engine():
    """claims exactly as production had it at 0126 (from the
    live \\d), one existing claim row carrying a number."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as conn:
        conn.execute(
            sa.text(
                "CREATE TABLE claims ("
                " id CHAR(36) PRIMARY KEY,"
                " owner_id CHAR(36) NOT NULL,"
                " claim_number VARCHAR(20) NOT NULL DEFAULT '',"
                " claim_year INTEGER NOT NULL DEFAULT 0,"
                " number_seq INTEGER NOT NULL DEFAULT 0,"
                " kind VARCHAR(30) NOT NULL DEFAULT 'insurance_disaster',"
                " description TEXT NOT NULL DEFAULT '',"
                " CONSTRAINT uq_claims_owner_year_kind_seq"
                " UNIQUE (owner_id, claim_year, kind, number_seq)"
                ")"
            )
        )
        conn.execute(
            sa.text(
                "INSERT INTO claims (id, owner_id, claim_number,"
                " claim_year, number_seq, kind, description) VALUES"
                " ('claim-1', 'owner-1', 'CL-2026-001', 2026, 1,"
                " 'warranty_repair', 'Cracked housing')"
            )
        )
    return engine


def _run(engine, fn) -> None:
    ctx = MigrationContext.configure(engine.connect())
    with Operations.context(ctx):
        fn()


def _columns(engine) -> set:
    with engine.connect() as conn:
        rows = conn.execute(sa.text("PRAGMA table_info(claims)")).fetchall()
    return {row[1] for row in rows}


def _unique_constraints(engine) -> set:
    # SQLite names a table-level UNIQUE constraint's backing
    # index sqlite_autoindex_*; the constraint's own name
    # survives only in the table's CREATE statement.
    with engine.connect() as conn:
        sql = conn.execute(
            sa.text(
                "SELECT sql FROM sqlite_master"
                " WHERE type = 'table' AND name = 'claims'"
            )
        ).scalar()
    return {"uq_claims_owner_year_kind_seq"} if (
        sql and "uq_claims_owner_year_kind_seq" in sql
    ) else set()


def test_migration_chains_off_0126():
    migration = _load_migration()
    assert migration.revision == "0127_claims_no_number"
    assert migration.down_revision == "0126_piece_brand_dealer"


def test_upgrade_drops_the_number_and_downgrade_restores_it():
    migration = _load_migration()
    engine = _pre_0127_engine()
    assert {"claim_number", "claim_year", "number_seq"} <= _columns(engine)
    assert "uq_claims_owner_year_kind_seq" in _unique_constraints(engine)

    _run(engine, migration.upgrade)
    cols = _columns(engine)
    assert "claim_number" not in cols
    assert "claim_year" not in cols
    assert "number_seq" not in cols
    assert "uq_claims_owner_year_kind_seq" not in _unique_constraints(engine)
    with engine.connect() as conn:
        row = conn.execute(
            sa.text("SELECT kind, description FROM claims WHERE id = 'claim-1'")
        ).fetchone()
    assert row == ("warranty_repair", "Cracked housing")

    _run(engine, migration.downgrade)
    cols = _columns(engine)
    assert {"claim_number", "claim_year", "number_seq"} <= cols
    assert "uq_claims_owner_year_kind_seq" in _unique_constraints(engine)
    with engine.connect() as conn:
        row = conn.execute(
            sa.text(
                "SELECT claim_number, description FROM claims"
                " WHERE id = 'claim-1'"
            )
        ).fetchone()
    # The columns return; the historical numbers do not.
    assert row == ("", "Cracked housing")
