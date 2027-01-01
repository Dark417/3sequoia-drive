import os
import pathlib
import sqlite3
import time

from sqlalchemy import ColumnElement, event, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from booking_service.models import Base, Reservation
from sequoia_common.db_columns import add_missing_columns, add_missing_indexes, require_tables
from sequoia_common.lock_wait import engine_options
from sequoia_common.sqlite_commit import drop_connection_on_failed_commit

DATA_DIR = pathlib.Path(__file__).resolve().parents[1] / ".data"
BUSY_MILLISECONDS = 5000  # the driver's default


def make_engine(url: str | None = None) -> AsyncEngine:
    url = url or os.environ.get("BOOKING_DB_URL")
    if not url:
        DATA_DIR.mkdir(exist_ok=True)
        url = f"sqlite+aiosqlite:///{(DATA_DIR / 'booking.db').as_posix()}"
    engine = create_async_engine(url, **engine_options(url))
    if engine.dialect.name == "sqlite":
        drop_connection_on_failed_commit(engine)

        @event.listens_for(engine.sync_engine, "checkout")
        def _usual_wait(dbapi_connection, _record, _proxy):  # commit_by may have shortened it for the one before
            dbapi_connection.cursor().execute(f"PRAGMA busy_timeout = {BUSY_MILLISECONDS}")

    return engine


async def commit_by(session: AsyncSession, stop_at: float, nothing: str) -> None:
    """Commit, or TimeoutError when that is not done by `stop_at` (time.monotonic()); `nothing` says what is not done then. The wait counts: with
    another connection in the middle of a read, SQLite's COMMIT waits for it, after every statement went through."""
    left = round((stop_at - time.monotonic()) * 1000)
    if left <= 0:
        raise TimeoutError(f"the database was busy for too long; nothing is {nothing}")
    # [SWITCH: LOCK_WAIT] local SQLite: COMMIT waits for the lock, at most until stop_at. dev Postgres (P8) has no such wait: its
    # COMMIT takes no lock, so there is nothing to set.
    connection = await session.connection()
    if connection.dialect.name == "sqlite":
        await connection.exec_driver_sql(f"PRAGMA busy_timeout = {min(left, BUSY_MILLISECONDS)}")
    try:
        await session.commit()
    except OperationalError as e:
        if getattr(e.orig, "sqlite_errorcode", None) != sqlite3.SQLITE_BUSY:
            raise
        raise TimeoutError(f"the database was busy for too long; nothing is {nothing}") from e


async def lock_vehicle(session: AsyncSession, reservation: ColumnElement[bool], vehicle_id: str | None = None) -> None:
    """[SWITCH: HAND_OVER_LOCK] Before an UPDATE of this reservation whose conditions read the other reservations of the vehicle
    (`vehicle_id`, or the one it has). local SQLite: nothing to do, one writer at a time. dev Postgres (P8): such UPDATEs of one
    vehicle queue on an advisory lock. Always the reservation's row first, then the vehicle: two callers never deadlock."""
    if session.get_bind().dialect.name == "postgresql":
        assigned = await session.scalar(select(Reservation.vehicle_id).where(reservation).with_for_update())
        await session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(vehicle_id or assigned, 0))))


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def init_db(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        if engine.dialect.name == "sqlite":
            await conn.run_sync(Base.metadata.create_all)
            await conn.run_sync(add_missing_columns, Base.metadata)
            await conn.run_sync(add_missing_indexes, Base.metadata)
        else:
            await conn.run_sync(require_tables, Base.metadata, "booking")
