"""P7-F0-T2: payment-service starts, answers /healthz and nothing else, and keeps its own ledger table."""
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

import httpx
import pytest
from sqlalchemy.exc import IntegrityError

from payment_service.db import init_db, make_engine, make_session_factory
from payment_service.main import app, lifespan
from payment_service.models import LedgerEntry


async def test_only_healthz_is_served(tmp_path, monkeypatch):
    file = tmp_path / "payment.db"
    monkeypatch.setenv("PAYMENT_DB_URL", f"sqlite+aiosqlite:///{file.as_posix()}")
    monkeypatch.setenv("PAYMENT_GRPC_PORT", "0")
    async with lifespan(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        r = await client.get("/healthz")
        assert (r.status_code, r.json()) == (200, {"status": "ok"})
        for path in ("/graphql", "/docs", "/openapi.json"):
            assert (await client.get(path)).status_code == 404
    with closing(sqlite3.connect(file)) as db:
        columns = [(name, kind, required) for _, name, kind, required, *_ in db.execute("PRAGMA table_info(ledger_entries)")]
    assert columns == [("id", "INTEGER", 1), ("entry_key", "VARCHAR", 1), ("reservation_id", "VARCHAR", 1), ("kind", "VARCHAR", 1),
                       ("amount_cents", "INTEGER", 1), ("authorization_key", "VARCHAR", 0), ("created_at", "DATETIME", 1),
                       ("host_id", "VARCHAR", 0)]  # P10-F4-T1, added at the end


async def test_a_ledger_from_p7_gets_the_host_column(tmp_path):
    """P10-F4-T1: init_db adds host_id (null) to a table created before P10; the old rows stay as they were."""
    file = tmp_path / "old.db"
    with closing(sqlite3.connect(file)) as db:
        db.execute("CREATE TABLE ledger_entries (id INTEGER NOT NULL PRIMARY KEY, entry_key VARCHAR NOT NULL UNIQUE, reservation_id VARCHAR NOT NULL,"
                   " kind VARCHAR NOT NULL, amount_cents INTEGER NOT NULL, authorization_key VARCHAR, created_at DATETIME NOT NULL)")
        db.execute("INSERT INTO ledger_entries VALUES (1, 'a', 'r', 'AUTHORIZE', 100, NULL, '2030-01-01 00:00:00.000000')")
        db.commit()
    engine = make_engine(f"sqlite+aiosqlite:///{file.as_posix()}")
    await init_db(engine)
    await engine.dispose()
    with closing(sqlite3.connect(file)) as db:
        assert db.execute("SELECT entry_key, host_id FROM ledger_entries").fetchall() == [("a", None)]


@pytest.fixture
async def sessions(tmp_path):
    engine = make_engine(f"sqlite+aiosqlite:///{(tmp_path / 'p.db').as_posix()}")
    await init_db(engine)
    yield make_session_factory(engine)
    await engine.dispose()


async def test_the_database_refuses_a_second_end_of_an_authorization(sessions):
    async def add(key: str, kind: str, about: str | None) -> None:
        async with sessions() as s:
            s.add(LedgerEntry(key=key, reservation_id="r", kind=kind, amount_cents=1, authorization_key=about, created_at=datetime.now(timezone.utc)))
            await s.commit()

    await add("a", "AUTHORIZE", None)
    await add("b", "AUTHORIZE", None)
    await add("c", "CAPTURE", "a")
    await add("c:charge", "CHARGE", "a")
    for key, kind, about in (("a:void", "VOID", "a"), ("c2", "CAPTURE", "a"), ("a", "AUTHORIZE", None)):
        with pytest.raises(IntegrityError):
            await add(key, kind, about)
    await add("b:void", "VOID", "b")
