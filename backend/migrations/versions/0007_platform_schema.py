"""Install the expanded Aurore schema alongside the v0.1 demo tables."""

from pathlib import Path

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    schema_sql = (Path(__file__).resolve().parents[2] / "aurore_schema.sql").read_text(encoding="utf-8")
    context = op.get_context()
    if context.as_sql:
        context.impl.static_output(schema_sql)
    else:
        connection = op.get_bind()
        with connection.connection.driver_connection.cursor() as cursor:
            cursor.execute("""
                SELECT to_regnamespace('aurore') IS NOT NULL,
                       to_regclass('aurore.facility_directory') IS NOT NULL,
                       to_regclass('aurore.published_library') IS NOT NULL
            """)
            schema_exists, has_directory, has_library = cursor.fetchone()
            if schema_exists:
                if not (has_directory and has_library):
                    raise RuntimeError("Existing aurore schema does not match the platform baseline.")
                # The local-only 0002 migration already installed this baseline.
                return
            # The script contains multiple PostgreSQL statements and PL/pgSQL bodies.
            cursor.execute(schema_sql, prepare=False)


def downgrade():
    raise RuntimeError("Revision 0007 contains patient data and cannot be automatically downgraded.")
