"""symptom lexicon with pg_trgm gin index

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa


revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    op.create_table(
        "symptom_lexicon",
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("category_id", sa.String(length=64), nullable=False),
        sa.Column("concept", sa.String(length=160), nullable=False),
        sa.Column("alias_text", sa.String(length=160), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column("is_red_flag", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("red_flag_code", sa.String(length=64), nullable=True),
        sa.Column("red_flag_label", sa.String(length=160), nullable=True),
        sa.CheckConstraint("language IN ('en', 'bn', 'mixed')", name="ck_symptom_lexicon_known_language"),
        sa.CheckConstraint(
            "(is_red_flag = false AND red_flag_code IS NULL AND red_flag_label IS NULL) OR "
            "(is_red_flag = true AND red_flag_code IS NOT NULL AND red_flag_label IS NOT NULL)",
            name="ck_symptom_lexicon_red_flag_metadata",
        ),
        sa.ForeignKeyConstraint(["category_id"], ["consultation_categories.id"], name="fk_symptom_lexicon_category_id_consultation_categories"),
        sa.PrimaryKeyConstraint("id", name="pk_symptom_lexicon"),
        sa.UniqueConstraint("alias_text", "category_id", name="uq_symptom_lexicon_alias_text"),
    )
    op.create_index("ix_symptom_lexicon_category_id", "symptom_lexicon", ["category_id"], unique=False)
    op.execute(
        "CREATE INDEX ix_symptom_lexicon_alias_trgm ON symptom_lexicon "
        "USING gin (alias_text gin_trgm_ops)"
    )


def downgrade():
    op.execute("DROP INDEX IF EXISTS ix_symptom_lexicon_alias_trgm")
    op.drop_index("ix_symptom_lexicon_category_id", table_name="symptom_lexicon")
    op.drop_table("symptom_lexicon")
