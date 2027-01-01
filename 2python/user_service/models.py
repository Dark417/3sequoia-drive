from datetime import date, datetime

from sqlalchemy import String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from sequoia_common.db_types import BigId, UtcDateTime


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String, unique=True)  # trimmed and lowercased
    password_hash: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)
    role: Mapped[str] = mapped_column(String, server_default="CUSTOMER")  # CUSTOMER, STAFF or ADMIN
    # The profile; saved once updateProfile succeeded, that is when full_name is set.
    full_name: Mapped[str | None]
    phone: Mapped[str | None]
    license_number: Mapped[str | None]
    license_expires_on: Mapped[date | None]
