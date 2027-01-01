from datetime import datetime

from sqlalchemy import ForeignKey, String, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from sequoia_common.db_types import BigId, UtcDateTime


class Base(DeclarativeBase):
    pass


class Location(Base):
    __tablename__ = "locations"

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    code: Mapped[str] = mapped_column(String, unique=True)
    name: Mapped[str]
    city: Mapped[str]
    state: Mapped[str]
    opening_hours: Mapped[str | None]  # P6; null: not known
    airport_fee_cents: Mapped[int] = mapped_column(server_default=text("0"), default=0)  # P7, card D2: once per rental picked up here


class Vehicle(Base):
    __tablename__ = "vehicles"

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    make: Mapped[str]
    model: Mapped[str]
    year: Mapped[int]
    vehicle_class: Mapped[str]  # VehicleClass enum name
    seats: Mapped[int]
    transmission: Mapped[str]  # Transmission enum name
    daily_rate_cents: Mapped[int]
    location_id: Mapped[int] = mapped_column(BigId, ForeignKey("locations.id"))
    retired_at: Mapped[datetime | None] = mapped_column(UtcDateTime)  # P6; null: in use
    # P9: a host's vehicle. owner_id is the host's user id; null: a company vehicle. Its location is its own (code H-<id>).
    owner_id: Mapped[str | None]
    instant_book: Mapped[bool] = mapped_column(server_default=text("1"), default=True)  # always true for a company vehicle
    pickup_address: Mapped[str | None]  # card D1: never on the Location; booking shows it on confirmed reservations only

    location: Mapped[Location] = relationship()


class ClassRate(Base):
    """P6: the daily rate of a class at a location; it goes before the vehicles' own rates (card D3)."""

    __tablename__ = "class_rates"

    location_id: Mapped[int] = mapped_column(BigId, ForeignKey("locations.id"), primary_key=True)
    vehicle_class: Mapped[str] = mapped_column(String, primary_key=True)
    daily_rate_cents: Mapped[int]


class VehicleHold(Base):
    """A vehicle is taken for [start_at, end_at). Written only by holds.py (Design Doc 4.3)."""

    __tablename__ = "vehicle_holds"

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(BigId, ForeignKey("vehicles.id"), index=True)
    start_at: Mapped[datetime] = mapped_column(UtcDateTime)
    end_at: Mapped[datetime] = mapped_column(UtcDateTime)
    reservation_id: Mapped[str] = mapped_column(String, unique=True)  # the hold's key: see fleet.proto, "Holds (P6)"
    # P6. Older rows: a reservation's, of unknown age, without a code.
    kind: Mapped[str] = mapped_column(String, server_default="RESERVATION")  # or MAINTENANCE
    created_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    confirmation_code: Mapped[str | None]
    # P7: a one-way rental to this location; until move_vehicle the hold counts as if it had no end. Null: back where it was, or moved.
    dropoff_location_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("locations.id"))
    # PR13-4 (card = A): a class hold's answer, so that a retry gives the same one. Null: not by class, or from before.
    daily_rate_cents: Mapped[int | None]
    airport_fee_cents: Mapped[int | None]
