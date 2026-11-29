"""Library admission (sheet row 325, Ryan 2026-11-23).

Ryan's words: "The only way a tool gets listed in that
library where users can pull from is if the tool was scraped
from the actual tools distributors website or catalog of
some sort, or if more than 5 people have all agreed on
accepting a 3rd party's information about it. Only verified
tools get put in the library."

Adds catalog_products.admitted — whether a record may be
pulled from the library at all — and catalog_acceptances,
the per-user acceptance log whose distinct-user count past
five admits a parked third-party record. The backfill
admits what Ryan's rule already covers: every seed
(printed-catalog) and verified record, plus web candidates
whose source page sits on a known maker domain. Everything
else stays parked until consensus or an admin verdict.

Revision ID: 0120_catalog_admission
Revises: 0119_catalog_bad_matches
Create Date: 2026-11-23
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0120_catalog_admission"
down_revision = "0119_catalog_bad_matches"
branch_labels = None
depends_on = None

# Kept in step with admission.MAKER_DOMAINS.
_MAKER_DOMAINS = (
    "snapon.com",
    "matcotools.com",
    "mactools.com",
    "cornwelltools.com",
    "dewalt.com",
    "milwaukeetool.com",
)


def upgrade() -> None:
    op.add_column(
        "catalog_products",
        sa.Column(
            "admitted",
            sa.Boolean(),
            nullable=False,
            server_default="false",
        ),
    )
    op.execute(
        "UPDATE catalog_products SET admitted = true "
        "WHERE status IN ('seed', 'verified')"
    )
    clauses = []
    for domain in _MAKER_DOMAINS:
        clauses.append(f"source_url LIKE '%://{domain}/%'")
        clauses.append(f"source_url LIKE '%://%.{domain}/%'")
    op.execute(
        "UPDATE catalog_products SET admitted = true "
        "WHERE source_url IS NOT NULL AND (" + " OR ".join(clauses) + ")"
    )
    op.create_table(
        "catalog_acceptances",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id"),
            nullable=False,
        ),
        sa.Column("brand_key", sa.String(120), nullable=False),
        sa.Column("model_key", sa.String(120), nullable=False),
        sa.Column("acceptance_key", sa.String(500), nullable=False),
        sa.Column("source_url", sa.String(1000), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "user_id",
            "brand_key",
            "model_key",
            "acceptance_key",
            name="uq_acceptance_user_product_data",
        ),
    )
    op.create_index(
        "ix_catalog_acceptances_user_id",
        "catalog_acceptances",
        ["user_id"],
    )
    op.create_index(
        "ix_catalog_acceptances_brand_key",
        "catalog_acceptances",
        ["brand_key"],
    )
    op.create_index(
        "ix_catalog_acceptances_model_key",
        "catalog_acceptances",
        ["model_key"],
    )
    op.create_index(
        "ix_catalog_acceptances_acceptance_key",
        "catalog_acceptances",
        ["acceptance_key"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_catalog_acceptances_acceptance_key",
        table_name="catalog_acceptances",
    )
    op.drop_index(
        "ix_catalog_acceptances_model_key",
        table_name="catalog_acceptances",
    )
    op.drop_index(
        "ix_catalog_acceptances_brand_key",
        table_name="catalog_acceptances",
    )
    op.drop_index(
        "ix_catalog_acceptances_user_id",
        table_name="catalog_acceptances",
    )
    op.drop_table("catalog_acceptances")
    op.drop_column("catalog_products", "admitted")
