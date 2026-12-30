"""Install the expanded Aurore schema alongside the v0.1 demo tables."""

from pathlib import Path

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    schema_sql = (Path(__file__).resolve().parents[2] / "aurore_schema.sql").read_text(encoding="utf-8")
    context = op.get_context()
    if context.as_sql:
        context.impl.static_output(schema_sql)
    else:
        # The checked-in script contains multiple PostgreSQL statements and PL/pgSQL bodies.
        with op.get_bind().connection.driver_connection.cursor() as cursor:
            cursor.execute(schema_sql, prepare=False)


def downgrade():
    raise RuntimeError("Revision 0002 contains patient data and cannot be automatically downgraded.")
