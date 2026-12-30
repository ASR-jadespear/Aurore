import os

from sqlalchemy import create_engine, make_url
from sqlalchemy.engine import Engine


def database_url():
    url = os.getenv("DATABASE_URL")
    if not url or not url.strip():
        raise RuntimeError(
            "DATABASE_URL is required. Start the local PostgreSQL service and export "
            "the postgresql+psycopg connection URL in this terminal. See README.md."
        )
    return url


def make_engine(url: str) -> Engine:
    parsed = make_url(url)
    if parsed.drivername != "postgresql+psycopg":
        raise ValueError("Use a postgresql+psycopg DATABASE_URL")
    # The Compose login and the platform schema are both named aurore.
    # A default "$user", public path would resolve demo ORM names to platform tables.
    options = parsed.query.get("options", "")
    if not isinstance(options, str):
        raise ValueError("DATABASE_URL must specify at most one PostgreSQL options parameter")
    return create_engine(parsed.update_query_dict({"options": f"-csearch_path=public {options}".strip()}),
                         pool_pre_ping=True)
