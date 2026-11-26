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
    return create_engine(parsed, pool_pre_ping=True)
