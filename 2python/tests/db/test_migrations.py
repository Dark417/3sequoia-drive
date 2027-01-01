"""P8: the Flyway migrations make the tables and columns that the python services make in SQLite.

Needs a Postgres server (PG_URL, a role with CREATEDB) and a JDK, so it is not part of `verify.py logic`:
`python -m pytest 2python/tests/db -q`. It makes its own databases and drops only those.
"""
import asyncio
import importlib
import os
import pathlib
import sys
import uuid
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import pytest
from sqlalchemy import create_engine, inspect

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3] / "scripts"))
from migrate import SERVICES, migrate  # noqa: E402

PG_URL = os.environ.get("PG_URL", "postgresql://sequoia:sequoia@localhost:5432/postgres")  # Tasks 13.1
POSTGRES_ONLY = {"vehicle_holds": {"order_id"}}


async def _ask(url: str, query: str) -> list:
    db = await asyncpg.connect(url, timeout=10)
    try:
        return await db.fetch(query)
    finally:
        await db.close()


def sqlite_columns(service: str) -> dict[str, set[str]]:
    engine = create_engine("sqlite://")
    importlib.import_module(f"{service}_service.models").Base.metadata.create_all(engine)
    tables = inspect(engine)
    return {t: {c["name"] for c in tables.get_columns(t)} for t in tables.get_table_names()}


def postgres_columns(url: str) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for row in asyncio.run(_ask(url, "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public'")):
        found.setdefault(row["table_name"], set()).add(row["column_name"])
    found.pop("flyway_schema_history", None)
    return {t: columns - POSTGRES_ONLY.get(t, set()) for t, columns in found.items()}


@pytest.mark.parametrize("service", SERVICES)
def test_the_migrations_make_the_same_tables_and_columns_as_sqlite(service):
    name = f"migrations_{service}_{uuid.uuid4().hex[:8]}"
    url = urlunsplit(urlsplit(PG_URL)._replace(path="/" + name))
    asyncio.run(_ask(PG_URL, f"CREATE DATABASE {name}"))
    try:
        migrate(service, url)
        assert postgres_columns(url) == sqlite_columns(service)
    finally:
        asyncio.run(_ask(PG_URL, f"DROP DATABASE {name} WITH (FORCE)"))
