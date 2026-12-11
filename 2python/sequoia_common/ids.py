"""Numeric string ids. Anything that is not a non-negative integer in the signed 64-bit range is 'not found'."""

MAX_ID = 2**63 - 1


def parse_id(value: str) -> int | None:
    if not (value.isascii() and value.isdigit()):
        return None
    number = int(value)
    return number if number <= MAX_ID else None
