"""The only place that writes vehicle_holds (Design Doc 4.3, invariant I3)."""
from datetime import datetime

from sqlalchemy import delete, exists, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from fleet_service.db import IMMEDIATE
from fleet_service.models import Vehicle, VehicleHold


class VehicleNotFoundError(Exception):
    pass


class NotAllowedError(Exception):
    """The vehicle is retired (P6)."""


class HoldOverlapError(Exception):
    """Another hold overlaps the window, or the reservation_id already holds a different window."""


def overlaps(start_at: datetime, end_at: datetime):
    """SQL condition: a hold overlaps [start_at, end_at). Half-open, so back-to-back is not an overlap."""
    return (VehicleHold.start_at < end_at) & (VehicleHold.end_at > start_at)


async def create_hold(
    session_factory: async_sessionmaker[AsyncSession],
    vehicle_id: int,
    start_at: datetime,
    end_at: datetime,
    reservation_id: str,
) -> None:
    if end_at <= start_at:
        raise ValueError("end_at must be after start_at")
    async with session_factory() as session:
        # [SWITCH: HOLD_LOCK] local SQLite: BEGIN IMMEDIATE serialises writers across processes.
        # dev Postgres (P8): an EXCLUDE USING gist constraint rejects the overlapping row instead.
        await session.connection(execution_options=IMMEDIATE)
        same = await session.scalar(select(VehicleHold).where(VehicleHold.reservation_id == reservation_id))
        if same is not None:
            if (same.vehicle_id, same.start_at, same.end_at) == (vehicle_id, start_at, end_at):
                return  # idempotent retry
            raise HoldOverlapError(f"reservation {reservation_id} already holds another window")
        vehicle = await session.get(Vehicle, vehicle_id)
        if vehicle is None:
            raise VehicleNotFoundError(vehicle_id)
        if vehicle.retired_at is not None:
            raise NotAllowedError(f"vehicle {vehicle_id} is retired")
        taken = await session.scalar(
            select(exists().where(VehicleHold.vehicle_id == vehicle_id, overlaps(start_at, end_at)))
        )
        if taken:
            raise HoldOverlapError(f"vehicle {vehicle_id} is held during that window")
        session.add(VehicleHold(vehicle_id=vehicle_id, start_at=start_at, end_at=end_at, reservation_id=reservation_id))
        await session.commit()


async def release_hold(session_factory: async_sessionmaker[AsyncSession], reservation_id: str) -> None:
    """Delete the reservation's hold; no hold is also success."""
    async with session_factory() as session:
        await session.execute(delete(VehicleHold).where(VehicleHold.reservation_id == reservation_id))
        await session.commit()
