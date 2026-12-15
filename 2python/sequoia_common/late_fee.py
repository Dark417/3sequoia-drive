"""The late fee of a returned vehicle (card D1 = A; contracts/graphql/booking.graphqls, Reservation.lateFeeCents). Pure."""
from datetime import datetime, timedelta

GRACE = timedelta(minutes=29)
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
HOURS_PER_DAY_RATE = 6  # six started hours cost a whole day


def late_fee_cents(return_at: datetime, returned_at: datetime, daily_rate_cents: int) -> int:
    """Real elapsed time between two aware instants, so a daylight-saving change does not matter."""
    late = returned_at - return_at
    if late <= GRACE:
        return 0
    days, rest = divmod(late, DAY)
    hours = -(-rest // HOUR)  # started hours
    return days * daily_rate_cents + min(daily_rate_cents, -(-daily_rate_cents * hours // HOURS_PER_DAY_RATE))
