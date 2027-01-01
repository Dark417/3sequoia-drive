import os
import pathlib

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from payment_service.models import Base
from sequoia_common.db_columns import add_missing_columns, add_missing_indexes, require_tables
from sequoia_common.lock_wait import engine_options
from sequoia_common.sqlite_commit import drop_connection_on_failed_commit
from sequoia_common.sqlite_tx import emit_own_begin

DATA_DIR = pathlib.Path(__file__).resolve().parents[1] / ".data"


def make_engine(url: str | None = None) -> AsyncEngine:
    url = url or os.environ.get("PAYMENT_DB_URL")
    if not url:
        DATA_DIR.mkdir(exist_ok=True)
        url = f"sqlite+aiosqlite:///{(DATA_DIR / 'payment.db').as_posix()}"
    engine = create_async_engine(url, **engine_options(url))
    if engine.dialect.name == "sqlite":
        emit_own_begin(engine)
        drop_connection_on_failed_commit(engine)
    return engine


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def init_db(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        if engine.dialect.name == "sqlite":
            await conn.run_sync(Base.metadata.create_all)
            await conn.run_sync(add_missing_columns, Base.metadata)  # P10: host_id on a ledger from P7 to P9
            await conn.run_sync(add_missing_indexes, Base.metadata)
        else:
            await conn.run_sync(require_tables, Base.metadata, "payment")
