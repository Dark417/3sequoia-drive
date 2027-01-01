from datetime import datetime

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint, false
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from booking_service.pricing import Item, Price
from sequoia_common.db_types import BigId, UtcDateTime


class Base(DeclarativeBase):
    pass


class LineItem(Base):
    """P7: one line of a reservation's price, as booked. Replaced as a whole when the dates change."""

    __tablename__ = "reservation_line_items"

    reservation_id: Mapped[str] = mapped_column(ForeignKey("reservations.id"), primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)  # from 0, the order of the contract
    kind: Mapped[str]  # LineItemKind enum name
    option_code: Mapped[str | None]
    quantity: Mapped[int]
    amount_cents: Mapped[int]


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
    # P7. Where the vehicle was when it was booked, and where it comes back; null on rows from before P7, which have no line items either.
    pickup_location_id: Mapped[str | None]
    dropoff_location_id: Mapped[str | None]
    # A one-way rental is back, and fleet does not know yet where the vehicle belongs now (pending.py).
    move_pending: Mapped[bool] = mapped_column(server_default=false(), default=False, index=True)
    payment_method: Mapped[str | None]  # PaymentMethod enum name; null, like the next one, on rows from before P7
    authorization_key: Mapped[str | None]  # the authorization in payment this reservation relies on; a change of dates gets a new one
    host_id: Mapped[str | None]  # P9: the vehicle's host when it was booked; null: a company vehicle
    pickup_address: Mapped[str | None]  # P9: the host's pick-up address when it was booked (card D1: shown while CONFIRMED to COMPLETED)
    expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime)  # P9: until when the host can accept a request; null: it did not wait
    cancelled_by_host: Mapped[bool] = mapped_column(server_default=false(), default=False)  # P9: hostCancelReservation (card D7)
    payment_pending: Mapped[bool] = mapped_column(server_default=false(), default=False, index=True)  # has ended, and payment does not know yet
    line_items: Mapped[list[LineItem]] = relationship(order_by=LineItem.position, lazy="selectin", cascade="all, delete-orphan")

    @property
    def items(self) -> tuple[Item, ...]:
        """The lines of the price; of a row from before P7, the two it had."""
        return tuple(Item(i.kind, i.amount_cents, i.option_code, i.quantity) for i in self.line_items) or (
            Item("RENTAL", self.subtotal_cents), Item("TAX", self.tax_cents))

    @property
    def one_way_to(self) -> str:
        """The drop-off location of a one-way rental, else ""."""
        return "" if self.dropoff_location_id in (None, self.pickup_location_id) else self.dropoff_location_id

    @property
    def hold(self) -> str:
        return self.hold_key or self.id


class Review(Base):
    """P10: one side's review of a COMPLETED reservation. Never changed; an Admin only hides it (card D4).
    Whether it is public is decided when it is read (reviews.py), not stored."""

    __tablename__ = "reviews"
    __table_args__ = (UniqueConstraint("reservation_id", "author_role"),)  # once per side: of two at once the database keeps one

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    reservation_id: Mapped[str] = mapped_column(ForeignKey("reservations.id"), index=True)
    author_role: Mapped[str]  # ReviewRole enum name
    author_id: Mapped[str]
    stars: Mapped[int]
    text: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)
    hidden: Mapped[bool] = mapped_column(server_default=false(), default=False)


def price_columns(p: Price) -> dict:
    return {"days": p.days, "daily_rate_cents": p.daily_rate_cents, "subtotal_cents": p.subtotal_cents, "tax_cents": p.tax_cents, "total_cents": p.total_cents}


def line_items(p: Price) -> list[LineItem]:
    return [LineItem(position=n, kind=i.kind, option_code=i.option_code, quantity=i.quantity, amount_cents=i.amount_cents) for n, i in enumerate(p.items)]
