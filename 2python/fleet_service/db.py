import os
import pathlib

from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from fleet_service.models import Base, Location
from fleet_service.seed import load_seed
from sequoia_common.db_columns import add_missing_columns
from sequoia_common.sqlite_commit import drop_connection_on_failed_commit

DATA_DIR = pathlib.Path(__file__).resolve().parents[1] / ".data"

# Execution option that makes a SQLite transaction start with BEGIN IMMEDIATE (take the write lock first).
IMMEDIATE = {"sqlite_begin_immediate": True}


def make_engine(url: str | None = None) -> AsyncEngine:
    url = url or os.environ.get("FLEET_DB_URL")
    if not url:
        DATA_DIR.mkdir(exist_ok=True)
        url = f"sqlite+aiosqlite:///{(DATA_DIR / 'fleet.db').as_posix()}"
    engine = create_async_engine(url)
    if engine.dialect.name == "sqlite":
        _emit_own_begin(engine)
        drop_connection_on_failed_commit(engine)
    return engine


def _emit_own_begin(engine: AsyncEngine) -> None:
    """Python/FastAPI-specific: pysqlite/aiosqlite defer BEGIN; take it over so holds can use BEGIN IMMEDIATE.

    Recipe from the SQLAlchemy SQLite docs ("Serializable isolation / Savepoints / Transactional DDL").
    The busy timeout stays at the driver default of 5 s.
    """

    @event.listens_for(engine.sync_engine, "connect")
    def _no_driver_begin(dbapi_connection, _record):
        dbapi_connection.isolation_level = None

    @event.listens_for(engine.sync_engine, "begin")
    def _begin(conn):
        immediate = conn.get_execution_options().get("sqlite_begin_immediate")
        conn.exec_driver_sql("BEGIN IMMEDIATE" if immediate else "BEGIN")


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def init_db(engine: AsyncEngine) -> None:
    """Create tables, add the columns an older database lacks (P6), then load the seed if `locations` is empty."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(add_missing_columns, Base.metadata)
    async with make_session_factory(engine)() as session:
        if await session.scalar(select(func.count()).select_from(Location)) == 0:
            await load_seed(session)
