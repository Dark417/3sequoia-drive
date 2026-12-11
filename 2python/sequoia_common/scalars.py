"""The `DateTime` GraphQL scalar shared by every Python subgraph (Design Doc 4.5)."""
from datetime import datetime, timezone
from typing import NewType

import strawberry
from graphql import GraphQLError

INVALID_MESSAGE = "Invalid DateTime: expected ISO-8601 with an offset"


def parse_datetime(value: str) -> datetime:
    """ISO-8601 with `Z` or an offset -> aware UTC datetime. No offset: ValueError."""
    if not isinstance(value, str):
        raise ValueError(INVALID_MESSAGE)
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError(INVALID_MESSAGE)
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError) as e:  # year 0, offset pushing past year 9999, garbage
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
            "Input is any ISO-8601 date-time with an offset or Z; a value without an offset is rejected."
        ),
        serialize=format_datetime,
        parse_value=parse_datetime_input,
    )
}
