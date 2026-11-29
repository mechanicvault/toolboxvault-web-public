"""Migration 0129 (the Roadmap feature is removed, sheet row 441).

Runs the migration's real upgrade()/downgrade() against a
hand-built roadmap_entries table in exactly its live production
shape (verified from the live \\d on 2026-11-29) with the one
stored row, and pins:

- upgrade drops the table (and its row with it);
- downgrade recreates the table EMPTY in the same shape;
- the chain links 0129 -> 0128.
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
    / "0129_drop_roadmap_entries.py"
)


def _load_migration():
    spec = importlib.util.spec_from_file_location(
        "migration_0129_drop_roadmap_entries", _MIGRATION_PATH
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pre_0129_engine():
    """roadmap_entries exactly as production had it at 0128
    (from the live \\d), with the one leftover test post."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as conn:
        conn.execute(
            sa.text(
                "CREATE TABLE roadmap_entries ("
                " id CHAR(36) PRIMARY KEY,"
                " title VARCHAR(200) NOT NULL,"
                " note TEXT NOT NULL DEFAULT '',"
                " stage VARCHAR(20) NOT NULL DEFAULT 'idea',"
                " sort_order INTEGER NOT NULL DEFAULT 0,"
                " created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                " updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP"
                ")"
            )
        )
        conn.execute(
            sa.text(
                "INSERT INTO roadmap_entries (id, title, note, stage)"
                " VALUES ('entry-1', 'Test road map', '', 'idea')"
            )
        )
    return engine


def _run(engine, fn) -> None:
    ctx = MigrationContext.configure(engine.connect())
    with Operations.context(ctx):
        fn()


def test_chain_links():
    migration = _load_migration()
    assert migration.revision == "0129_drop_roadmap_entries"
    assert migration.down_revision == "0128_users_tbv_account_numbers"


def test_upgrade_drops_and_downgrade_recreates_empty():
    migration = _load_migration()
    engine = _pre_0129_engine()
    inspector = sa.inspect(engine)
    assert "roadmap_entries" in inspector.get_table_names()

    _run(engine, migration.upgrade)
    inspector = sa.inspect(engine)
    assert "roadmap_entries" not in inspector.get_table_names()

    _run(engine, migration.downgrade)
    inspector = sa.inspect(engine)
    assert "roadmap_entries" in inspector.get_table_names()
    columns = {
        c["name"]: c for c in inspector.get_columns("roadmap_entries")
    }
    assert set(columns) == {
        "id", "title", "note", "stage", "sort_order",
        "created_at", "updated_at",
    }
    with engine.connect() as conn:
        count = conn.execute(
            sa.text("SELECT count(*) FROM roadmap_entries")
        ).scalar()
    assert count == 0
