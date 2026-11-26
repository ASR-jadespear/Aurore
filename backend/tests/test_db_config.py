import pytest

from aurore.db import database_url


@pytest.mark.parametrize("value", [None, "", "  "])
def test_missing_database_url_gives_startup_instructions(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("DATABASE_URL", raising=False)
    else:
        monkeypatch.setenv("DATABASE_URL", value)

    with pytest.raises(RuntimeError, match="DATABASE_URL is required.*README.md"):
        database_url()
