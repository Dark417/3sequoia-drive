"""The one place that says what a vehicle costs per day (P6, card D3): the class rate when one is set, else its own rate."""
from sqlalchemy import func, select

from fleet_service.models import ClassRate, Vehicle


def daily_rate():
    """SQL expression for a query that selects from `vehicles`. GraphQL, gRPC and the price sort all use it."""
    class_rate = select(ClassRate.daily_rate_cents).where(
        ClassRate.location_id == Vehicle.location_id, ClassRate.vehicle_class == Vehicle.vehicle_class,
    ).correlate(Vehicle).scalar_subquery()
    return func.coalesce(class_rate, Vehicle.daily_rate_cents)
