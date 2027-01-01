"""SQLAlchemy column types shared by every Python service."""
from datetime import datetime, timezone

from sqlalchemy import BigInteger, DateTime, Integer, TypeDecorator

# An id column: bigint on Postgres (an id of up to 2^63-1 may be asked for); INTEGER on SQLite, which only then numbers the rows itself.
BigId = BigInteger().with_variant(Integer(), "sqlite")


class UtcDateTime(TypeDecorator):
    """Stores aware datetimes as naive UTC (SQLite has no time zones); reads them back as aware UTC."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("naive datetime: pass an aware UTC datetime")
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect) -> datetime | None:
        return value.replace(tzinfo=timezone.utc) if value is not None else None
