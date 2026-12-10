"""Quote and time rules (Design Doc 4.5). Pure functions: the caller passes `now`."""
from dataclasses import dataclass
from datetime import datetime, timedelta

DAY = timedelta(days=1)
MAX_RENTAL = timedelta(days=30)


@dataclass(frozen=True)
class Price:
    days: int
    daily_rate_cents: int
    subtotal_cents: int
    tax_cents: int
    total_cents: int


def validate_times(pickup_at: datetime, return_at: datetime, now: datetime) -> str | None:
    """The error code of the first broken rule, in the contract's order; None when the times are fine."""
    if return_at <= pickup_at:
        return "INVALID_DATES"
    if pickup_at < now:
        return "PICKUP_IN_PAST"
    if return_at - pickup_at > MAX_RENTAL:
        return "RENTAL_TOO_LONG"
    return None


def quote(daily_rate_cents: int, pickup_at: datetime, return_at: datetime) -> Price:
    days = max(1, -((pickup_at - return_at) // DAY))  # ceil of a timedelta ratio, exact
    subtotal = days * daily_rate_cents
    tax = (subtotal * 825 + 5000) // 10000  # 8.25 %, half up, integers only
    return Price(days, daily_rate_cents, subtotal, tax, subtotal + tax)
