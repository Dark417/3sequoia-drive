from datetime import datetime

from sqlalchemy import Index, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from sequoia_common.db_types import UtcDateTime


class Base(DeclarativeBase):
    pass


class Reservation(Base):
    """A customer's booking of one vehicle for [pickup_at, return_at), with the price fixed at booking time."""

    __tablename__ = "reservations"
    __table_args__ = (Index("ix_reservations_status_pickup_at", "status", "pickup_at"),)  # the no-show job's query

    id: Mapped[str] = mapped_column(String, primary_key=True)  # UUID, chosen before CreateHold
    confirmation_code: Mapped[str] = mapped_column(String, unique=True)
    vehicle_id: Mapped[str]  # fleet's id; booking never reads fleet's tables
    customer_id: Mapped[str] = mapped_column(String, index=True)  # the token's sub (user-service id); "demo" on rows from P1
    pickup_at: Mapped[datetime] = mapped_column(UtcDateTime)
    return_at: Mapped[datetime] = mapped_column(UtcDateTime)
    status: Mapped[str]  # ReservationStatus enum name
    days: Mapped[int]
    daily_rate_cents: Mapped[int]
    subtotal_cents: Mapped[int]
    tax_cents: Mapped[int]
    total_cents: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)
    # P5, the counter: null until pick-up and until return. Fuel is in eighths of a tank.
    picked_up_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    returned_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    odometer_out: Mapped[int | None]
    odometer_in: Mapped[int | None]
    fuel_out: Mapped[int | None]
    fuel_in: Mapped[int | None]
    late_fee_cents: Mapped[int | None]
    final_total_cents: Mapped[int | None]
    # P6. The key of the hold in fleet this reservation relies on; null: its own id, as at booking time.
    hold_key: Mapped[str | None]
    booked_class: Mapped[str | None]  # VehicleClass enum name; null: the customer chose this very vehicle

    @property
    def hold(self) -> str:
        return self.hold_key or self.id
