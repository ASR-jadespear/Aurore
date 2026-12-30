import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import make_url
from sqlalchemy.schema import CreateSchema, DropSchema
from sqlalchemy.orm import Session

from aurore.db import make_engine
from aurore.main import create_app
from aurore.seed import seed

DEMO_HEADERS = {"X-Aurore-Demo": "local"}


@pytest.fixture
def engine():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.fail("Set TEST_DATABASE_URL to a local PostgreSQL database for integration tests.")
    admin = make_engine(url)
    schema = f"aurore_test_{uuid4().hex}"
    try:
        with admin.begin() as connection:
            connection.execute(CreateSchema(schema))
        scoped_url = make_url(url).update_query_dict({"options": f"-csearch_path={schema},public"})
        test_engine = make_engine(scoped_url)
        try:
            config = Config(Path(__file__).parents[1] / "alembic.ini")
            with test_engine.connect() as connection:
                config.attributes["connection"] = connection
                command.upgrade(config, "0006")
            with Session(test_engine) as db, db.begin():
                seed(db, datetime.now(UTC).date())
            yield test_engine
        finally:
            test_engine.dispose()
            with admin.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
    finally:
        admin.dispose()


@pytest.fixture
def client(engine):
    app = create_app(engine)
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 5050), headers=DEMO_HEADERS) as test_client:
        yield test_client
