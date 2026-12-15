"""P5-F3-T1: the late fee table (card D1 = A)."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from sequoia_common.late_fee import late_fee_cents

DUE = datetime(2030, 6, 4, 10, tzinfo=timezone.utc)


def d(days=0, h=0, m=0, s=0) -> timedelta:
    return timedelta(days=days, hours=h, minutes=m, seconds=s)


@pytest.mark.parametrize("late, at_6000, at_5000", [
    (d(), 0, 0),
    (-d(days=2), 0, 0),
    (d(s=1), 0, 0),
    (d(m=29), 0, 0),
    (d(m=29, s=1), 1000, 834),  # 5000 / 6 = 833.33: rounded up
    (d(m=30), 1000, 834),
    (d(m=59), 1000, 834),
    (d(h=1), 1000, 834),
    (d(h=1, s=1), 2000, 1667),
    (d(h=5), 5000, 4167),
    (d(h=5, m=1), 6000, 5000),  # the sixth hour has started: a whole day
    (d(h=6), 6000, 5000),
    (d(h=23, m=59), 6000, 5000),
    (d(days=1), 6000, 5000),
    (d(days=1, s=1), 7000, 5834),  # no second grace after a whole day
    (d(days=1, h=3), 9000, 7500),
    (d(days=1, h=5, m=1), 12000, 10000),
    (d(days=10), 60000, 50000),
], ids=str)
def test_table(late, at_6000, at_5000):
    assert late_fee_cents(DUE, DUE + late, 6000) == at_6000
    assert late_fee_cents(DUE, DUE + late, 5000) == at_5000


def test_daylight_saving_counts_real_hours():
    dallas = ZoneInfo("America/Chicago")
    due = datetime(2030, 3, 10, 1, 30, tzinfo=dallas).astimezone(timezone.utc)  # clocks jump from 2:00 to 3:00
    back = datetime(2030, 3, 10, 3, 30, tzinfo=dallas).astimezone(timezone.utc)  # two hours on the wall, one hour later
    assert late_fee_cents(due, back, 6000) == 1000


@pytest.mark.parametrize("rate", [1, 5, 6, 7, 4999])
def test_never_more_than_a_day_per_started_day(rate):
    fees = [late_fee_cents(DUE, DUE + d(m=m), rate) for m in range(0, 3 * 24 * 60, 7)]
    assert fees == sorted(fees)
    assert fees[-1] == 3 * rate
