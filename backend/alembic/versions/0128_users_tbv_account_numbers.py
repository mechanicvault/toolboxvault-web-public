"""Sheet row 415: every account number becomes TBV- + its digits.

Ryan's order (2026-11-26): user account numbers were a mess of
formats — "TV-000482", "TV-M-000480", "TV-MS-000159" — because
the group segment was baked into the stored string. Every
account now carries ONE format: "TBV-" followed by its digits,
and the digits alone work as the connect key everywhere.

The digits themselves do NOT change: they come from the one
global account_number_seq sequence and are already unique
across accounts, so each user's numeric part stays exactly the
digits they have always had — only the prefix/segment shell
around them is rewritten. Verified against the live production
schema before shipping: users.account_number is varchar(16)
NOT NULL, and every stored value ends in a 6-digit run
(shapes TV-999999, TV-M-999999, TV-MS-999999).

The rewrite is a Python data migration (dialect-portable: the
test suite replays migrations on SQLite, which has no regex
substring). The downgrade recomputes the legacy segmented form
from each account's stored account_types — the segment was a
pure function of the group set, so it is fully recoverable.

Revision ID: 0128_users_tbv_account_numbers
Revises: 0127_claims_no_number
Create Date: 2026-11-26
"""
import json
import re

import sqlalchemy as sa
from alembic import op

revision = "0128_users_tbv_account_numbers"
down_revision = "0127_claims_no_number"
branch_labels = None
depends_on = None

_DIGITS = re.compile(r"(\d+)\s*$")

# The legacy segment letters, in the canonical order the old
# format_account_number used (account_types.canonical_order).
_SEGMENTS = (
    ("mechanic_technician", "M"),
    ("shop_company", "S"),
    ("tool_dealer", "D"),
    ("insurance", "I"),
)


def _digits_of(account_number: str) -> str | None:
    match = _DIGITS.search(account_number or "")
    return match.group(1) if match else None


def upgrade() -> None:
    bind = op.get_bind()
    users = sa.table(
        "users",
        sa.column("id"),  # untyped: ids pass through opaquely
        sa.column("account_number", sa.String),
    )
    rows = bind.execute(sa.select(users.c.id, users.c.account_number)).all()
    for user_id, account_number in rows:
        digits = _digits_of(account_number)
        if digits is None:
            continue
        new_number = f"TBV-{digits}"
        if new_number != account_number:
            bind.execute(
                users.update()
                .where(users.c.id == user_id)
                .values(account_number=new_number)
            )


def downgrade() -> None:
    bind = op.get_bind()
    users = sa.table(
        "users",
        sa.column("id"),  # untyped: ids pass through opaquely
        sa.column("account_number", sa.String),
        sa.column("account_types", sa.JSON),
    )
    rows = bind.execute(
        sa.select(users.c.id, users.c.account_number, users.c.account_types)
    ).all()
    for user_id, account_number, account_types in rows:
        digits = _digits_of(account_number)
        if digits is None:
            continue
        types = account_types
        if isinstance(types, str):
            try:
                types = json.loads(types)
            except ValueError:
                types = []
        if not isinstance(types, list):
            types = []
        segment = "".join(
            letter for name, letter in _SEGMENTS if name in types
        )
        old_number = f"TV-{segment}-{digits}" if segment else f"TV-{digits}"
        if old_number != account_number:
            bind.execute(
                users.update()
                .where(users.c.id == user_id)
                .values(account_number=old_number)
            )
