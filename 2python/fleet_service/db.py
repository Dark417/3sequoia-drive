import os
import pathlib

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from fleet_service.models import Base, Location, Vehicle
from fleet_service.seed import load_seed
from sequoia_common.db_columns import add_missing_columns, require_tables
from sequoia_common.lock_wait import engine_options
from sequoia_common.sqlite_commit import drop_connection_on_failed_commit
from sequoia_common.sqlite_tx import IMMEDIATE, emit_own_begin  # noqa: F401  IMMEDIATE is re-exported for holds and catalogue

DATA_DIR = pathlib.Path(__file__).resolve().parents[1] / ".data"


def make_engine(url: str | None = None) -> AsyncEngine:
    url = url or os.environ.get("FLEET_DB_URL")
    if not url:
        DATA_DIR.mkdir(exist_ok=True)
        url = f"sqlite+aiosqlite:///{(DATA_DIR / 'fleet.db').as_posix()}"
    engine = create_async_engine(url, **engine_options(url))
    if engine.dialect.name == "sqlite":
        emit_own_begin(engine)
        drop_connection_on_failed_commit(engine)
    return engine


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def begin_write(session: AsyncSession, *vehicles) -> None:
    """[SWITCH: HOLD_LOCK] Start a write transaction; until it ends nobody else holds or moves these vehicles (SQL conditions).
    local SQLite: BEGIN IMMEDIATE, one writer at a time. dev Postgres (P8): the rows of these vehicles are locked, in the order of
    their ids (no deadlock), so the writers of one vehicle queue; the constraint on vehicle_holds stays behind it."""
    connection = await session.connection(execution_options=IMMEDIATE)
    if vehicles and connection.dialect.name == "postgresql":
        await session.execute(select(Vehicle.id).where(*vehicles).order_by(Vehicle.id).with_for_update())


async def init_db(engine: AsyncEngine) -> None:
    """Create tables, add the columns an older database lacks (P6), then load the seed if `locations` is empty."""
    async with engine.begin() as conn:
        if engine.dialect.name == "sqlite":
            await conn.run_sync(Base.metadata.create_all)
            await conn.run_sync(add_missing_columns, Base.metadata)
        else:
            await conn.run_sync(require_tables, Base.metadata, "fleet")
    async with make_session_factory(engine)() as session:
        if await session.scalar(select(func.count()).select_from(Location)) == 0:
            await load_seed(session)
