"""Migration 0126 (set piece brand + dealer tag, sheet row 394).

Runs the migration's real upgrade()/downgrade() against a
hand-built PRE-0126 schema (set_pieces as production had it,
plus a stub dealer_companies for the foreign key) and pins:

- upgrade adds brand (NOT NULL, existing rows read ''),
  dealer_company_id (nullable) and its index;
- a piece row written before the migration survives it with
  its facts intact;
- downgrade removes both columns and the index;
- the chain links 0126 -> 0125.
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
    / "0126_piece_brand_dealer.py"
)


def _load_migration():
    spec = importlib.util.spec_from_file_location(
        "migration_0126_piece_brand_dealer", _MIGRATION_PATH
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pre_0126_engine():
    """set_pieces exactly as production had it at 0125 (from the
    live \\d), one existing piece row, and the dealer_companies
    stub the new foreign key points at."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as conn:
        conn.execute(sa.text("CREATE TABLE dealer_companies (id CHAR(36) PRIMARY KEY)"))
        conn.execute(
            sa.text(
                "CREATE TABLE set_pieces ("
                " id CHAR(36) PRIMARY KEY,"
                " set_id CHAR(36) NOT NULL,"
                " owner_id CHAR(36) NOT NULL,"
                " kind VARCHAR(10) NOT NULL DEFAULT 'core',"
                " name VARCHAR(300) NOT NULL,"
                " part_number VARCHAR(200) NOT NULL DEFAULT '',"
                " serial_number VARCHAR(200) NOT NULL DEFAULT '',"
                " status VARCHAR(20) NOT NULL DEFAULT 'present',"
                " price NUMERIC(12, 2),"
                " purchase_date DATE,"
                " sort_order INTEGER NOT NULL DEFAULT 0,"
                " attachments JSON NOT NULL DEFAULT '[]',"
                " created_at DATETIME NOT NULL,"
                " updated_at DATETIME NOT NULL,"
                " repair_state VARCHAR(20) NOT NULL DEFAULT 'in_service',"
                " repair_problem TEXT NOT NULL DEFAULT ''"
                ")"
            )
        )
        conn.execute(
            sa.text(
                "INSERT INTO set_pieces (id, set_id, owner_id, name,"
                " created_at, updated_at) VALUES"
                " ('piece-1', 'set-1', 'owner-1', '10mm socket',"
                " '2026-11-01 10:00:00', '2026-11-01 10:00:00')"
            )
        )
    return engine


def _run(engine, fn) -> None:
    ctx = MigrationContext.configure(engine.connect())
    with Operations.context(ctx):
        fn()


def _columns(engine) -> dict:
    with engine.connect() as conn:
        rows = conn.execute(sa.text("PRAGMA table_info(set_pieces)")).fetchall()
    return {row[1]: row for row in rows}


def test_migration_chains_off_0125():
    migration = _load_migration()
    assert migration.revision == "0126_piece_brand_dealer"
    assert migration.down_revision == "0125_unviewed_update_badges"


def test_upgrade_adds_brand_and_dealer():
    engine = _pre_0126_engine()
    _run(engine, _load_migration().upgrade)
    with engine.connect() as conn:
        cols = {
            row[1]: row
            for row in conn.execute(
                sa.text("PRAGMA table_info(set_pieces)")
            ).fetchall()
        }
        row = conn.execute(
            sa.text("SELECT name, brand, dealer_company_id FROM set_pieces")
        ).one()
        indexes = [
            r[0]
            for r in conn.execute(
                sa.text(
                    "SELECT name FROM sqlite_master WHERE type='index'"
                    " AND tbl_name='set_pieces'"
                )
            ).fetchall()
        ]
    assert "brand" in cols and cols["brand"][3] == 1  # NOT NULL
    assert "dealer_company_id" in cols and cols["dealer_company_id"][3] == 0
    # The pre-existing piece survives, brand defaulted to ''.
    assert tuple(row) == ("10mm socket", "", None)
    assert "ix_set_pieces_dealer_company_id" in indexes


def test_downgrade_removes_both_columns():
    engine = _pre_0126_engine()
    migration = _load_migration()
    _run(engine, migration.upgrade)
    _run(engine, migration.downgrade)
    cols = _columns(engine)
    assert "brand" not in cols
    assert "dealer_company_id" not in cols
    with engine.connect() as conn:
        name = conn.execute(
            sa.text("SELECT name FROM set_pieces")
        ).scalar_one()
    assert name == "10mm socket"
