"""Review PR #12, round 5: a commit that failed must not be written by the next user of the same pooled connection."""
import sqlite3

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from booking_service import db as booking_db
from fleet_service import db as fleet_db
from payment_service import db as payment_db
from user_service import db as user_db


@pytest.mark.parametrize("db", [booking_db, fleet_db, payment_db, user_db], ids=["booking", "fleet", "payment", "user"])
async def test_a_commit_that_was_refused_is_never_written(tmp_path, db):
    file = tmp_path / "x.db"
    engine = db.make_engine(f"sqlite+aiosqlite:///{file.as_posix()}")
    sessions = db.make_session_factory(engine)
    async with sessions() as s:
        await s.execute(text("CREATE TABLE t (x)"))
        await s.commit()
    reader = sqlite3.connect(file, isolation_level=None)
    reader.execute("BEGIN")
    reader.execute("SELECT count(*) FROM t").fetchone()
    with pytest.raises(OperationalError):
        async with sessions() as s:
            await s.execute(text("PRAGMA busy_timeout = 50"))
            await s.execute(text("INSERT INTO t VALUES ('refused')"))
            await s.commit()
    reader.close()
    for _ in range(2):  # whatever connection the pool gives
        async with sessions() as s:
            await s.execute(text("INSERT INTO t VALUES ('later')"))
            await s.commit()
    async with sessions() as s:
        assert (await s.execute(text("SELECT x FROM t"))).scalars().all() == ["later", "later"]
    await engine.dispose()
