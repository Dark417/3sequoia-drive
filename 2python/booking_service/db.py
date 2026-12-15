import os
import pathlib

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from booking_service.models import Base
from sequoia_common.db_columns import add_missing_columns, add_missing_indexes

DATA_DIR = pathlib.Path(__file__).resolve().parents[1] / ".data"


def make_engine(url: str | None = None) -> AsyncEngine:
    url = url or os.environ.get("BOOKING_DB_URL")
    if not url:
        DATA_DIR.mkdir(exist_ok=True)
        url = f"sqlite+aiosqlite:///{(DATA_DIR / 'booking.db').as_posix()}"
    return create_async_engine(url)


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def init_db(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(add_missing_columns, Base.metadata)
        await conn.run_sync(add_missing_indexes, Base.metadata)
