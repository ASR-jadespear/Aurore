from alembic import context

from aurore.db import database_url, make_engine
from aurore.models import Base


def migrate(connection):
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(url=database_url(), target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    provided = context.config.attributes.get("connection")
    if provided is not None:
        migrate(provided)
    else:
        engine = make_engine(database_url())
        try:
            with engine.connect() as connection:
                migrate(connection)
        finally:
            engine.dispose()
