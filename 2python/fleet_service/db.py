import os
import pathlib

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from fleet_service.models import Base, Location
from fleet_service.seed import load_seed

DATA_DIR = pathlib.Path(__file__).resolve().parents[1] / ".data"


def make_engine(url: str | None = None) -> AsyncEngine:
    url = url or os.environ.get("FLEET_DB_URL")
    if not url:
        DATA_DIR.mkdir(exist_ok=True)
        url = f"sqlite+aiosqlite:///{(DATA_DIR / 'fleet.db').as_posix()}"
    return create_async_engine(url)


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def init_db(engine: AsyncEngine) -> None:
    """Create tables, then load the seed if `locations` is empty."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with make_session_factory(engine)() as session:
        if await session.scalar(select(func.count()).select_from(Location)) == 0:
            await load_seed(session)
