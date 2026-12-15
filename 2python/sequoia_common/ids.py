"""Canonical numeric string ids: `0` or digits without a leading zero, up to the signed 64-bit maximum.
Anything else (`007`, `+7`, ` 7`, `7.0`, too big) is 'not found'."""
import re

MAX_ID = 2**63 - 1
_CANONICAL = re.compile(r"0|[1-9][0-9]*")


def parse_id(value: str) -> int | None:
    if len(value) > 19 or not _CANONICAL.fullmatch(value):  # length first: int() of 4301+ digits raises
        return None
    number = int(value)
    return number if number <= MAX_ID else None


def is_unicode(text: str) -> bool:
    """False for a lone surrogate, which JSON can carry but SQLite and protobuf cannot: such a value names nothing."""
    try:
        text.encode()
    except UnicodeEncodeError:
        return False
    return True
