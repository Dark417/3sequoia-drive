from datetime import datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from sequoia_common.db_types import UtcDateTime


class Base(DeclarativeBase):
    pass


class Location(Base):
    __tablename__ = "locations"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String, unique=True)
    name: Mapped[str]
    city: Mapped[str]
    state: Mapped[str]


class Vehicle(Base):
    __tablename__ = "vehicles"

    id: Mapped[int] = mapped_column(primary_key=True)
    make: Mapped[str]
    model: Mapped[str]
    year: Mapped[int]
    vehicle_class: Mapped[str]  # VehicleClass enum name
    seats: Mapped[int]
    transmission: Mapped[str]  # Transmission enum name
    daily_rate_cents: Mapped[int]
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.id"))

    location: Mapped[Location] = relationship()


class VehicleHold(Base):
    """A vehicle is taken for [start_at, end_at). Written only by holds.create_hold (Design Doc 4.3)."""

    __tablename__ = "vehicle_holds"

    id: Mapped[int] = mapped_column(primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(ForeignKey("vehicles.id"), index=True)
    start_at: Mapped[datetime] = mapped_column(UtcDateTime)
    end_at: Mapped[datetime] = mapped_column(UtcDateTime)
    reservation_id: Mapped[str] = mapped_column(String, unique=True)
