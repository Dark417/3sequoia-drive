"""The `DateTime` GraphQL scalar shared by every Python subgraph (Design Doc 4.5)."""
import re
from datetime import datetime, timezone
from typing import NewType

import strawberry
from graphql import GraphQLError

INVALID_MESSAGE = "Invalid DateTime: expected RFC 3339 with an offset"


_RFC3339 = re.compile(
    r"(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2})(?:\.(\d{1,9}))?(Z|[+-]\d{2}:\d{2})", re.ASCII
)


def parse_datetime(value: str) -> datetime:
    """RFC 3339 (`...T..:..:..[.f]Z` or an offset like `+05:30`) -> aware UTC datetime. Anything else: ValueError.

    Fraction digits beyond microseconds are dropped; callers cut to whole seconds where the design says so.
    """
    match = _RFC3339.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        raise ValueError(INVALID_MESSAGE)
    day, clock, fraction, zone = match.groups()
    if zone != "Z":  # Java ZoneOffset range: -18:00..+18:00, minutes 00..59
        hours, minutes = int(zone[1:3]), int(zone[4:6])
        if minutes > 59 or hours * 60 + minutes > 18 * 60:
            raise ValueError(INVALID_MESSAGE)
    micro = f".{fraction[:6]}" if fraction else ""
    try:
        parsed = datetime.fromisoformat(f"{day}T{clock}{micro}{'+00:00' if zone == 'Z' else zone}")
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError) as e:  # year 0, month 13, 02-30, offset pushing past year 9999
        raise ValueError(INVALID_MESSAGE) from e


def parse_datetime_input(value: str) -> datetime:
    """GraphQL input side of `parse_datetime`: one clean error with extensions.code INVALID_DATES."""
    try:
        return parse_datetime(value)
    except ValueError as e:
        raise GraphQLError(INVALID_MESSAGE, extensions={"code": "INVALID_DATES"}) from e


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
            "Input is RFC 3339 only: YYYY-MM-DDTHH:MM:SS, optional fraction, then Z or an offset like +05:00.\n"
            "The offset must be between -18:00 and +18:00, inclusive.\n"
            "Anything else (no offset, lowercase z, a space for T) is rejected with extensions.code INVALID_DATES."
        ),
        serialize=format_datetime,
        parse_value=parse_datetime_input,
    )
}
