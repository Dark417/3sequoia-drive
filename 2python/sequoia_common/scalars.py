"""The `DateTime` GraphQL scalar shared by every Python subgraph (Design Doc 4.5)."""
from datetime import datetime, timezone
from typing import NewType

import strawberry


def parse_datetime(value: str) -> datetime:
    """ISO-8601 with `Z` or an offset -> aware UTC datetime. No offset: ValueError."""
    if not isinstance(value, str):
        raise ValueError("DateTime must be a string")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"DateTime needs an offset or Z: {value!r}")
    return parsed.astimezone(timezone.utc)


def format_datetime(value: datetime) -> str:
    """Aware datetime -> `YYYY-MM-DDTHH:MM:SSZ` (UTC, seconds, literal Z)."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("cannot format a naive datetime")
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


DateTime = NewType("DateTime", datetime)
"""Annotation for DateTime fields and arguments. Register `SCALAR_MAP` in the schema config."""

# Python/FastAPI-specific: Strawberry's built-in DateTime emits "+00:00"; this one emits "Z" like the Java stack.
SCALAR_MAP = {
    DateTime: strawberry.scalar(
        name="DateTime",
        description=(
            "An instant in UTC. Output is always YYYY-MM-DDTHH:MM:SSZ (seconds precision, literal Z).\n"
            "Input is any ISO-8601 date-time with an offset or Z; a value without an offset is rejected."
        ),
        serialize=format_datetime,
        parse_value=parse_datetime,
    )
}
