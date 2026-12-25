"""The one place that says what a vehicle or a class costs per day (P6, card D3): the class rate when one is set, else the
vehicle's own rate, or for a class the lowest own rate of its vehicles. P9: class rates never apply to a host's vehicle."""
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fleet_service.models import ClassRate, Vehicle


def daily_rate():
    """SQL expression for a query that selects from `vehicles`. GraphQL, gRPC and the price sort all use it."""
    class_rate = select(ClassRate.daily_rate_cents).where(
        ClassRate.location_id == Vehicle.location_id, ClassRate.vehicle_class == Vehicle.vehicle_class, Vehicle.owner_id.is_(None),
    ).correlate(Vehicle).scalar_subquery()
    return func.coalesce(class_rate, Vehicle.daily_rate_cents)


async def class_daily_rate(session: AsyncSession, location_id: int, vehicle_class: str) -> int | None:
    """None when no vehicle of the class is in use there. Whether a vehicle is free does not matter."""
    return await session.scalar(select(func.min(daily_rate())).where(
        Vehicle.location_id == location_id, Vehicle.vehicle_class == vehicle_class, Vehicle.retired_at.is_(None), Vehicle.owner_id.is_(None)))
