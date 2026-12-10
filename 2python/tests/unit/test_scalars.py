from datetime import datetime, timedelta, timezone

import pytest

from sequoia_common.scalars import format_datetime, parse_datetime


def test_parse_z():
    assert parse_datetime("2030-01-02T03:04:05Z") == datetime(2030, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def test_parse_offset_converts_to_utc():
    got = parse_datetime("2030-01-02T08:04:05+05:00")
    assert got == datetime(2030, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    assert got.utcoffset() == timedelta(0)


def test_parse_fractional_seconds():
    assert parse_datetime("2030-01-02T03:04:05.250Z").microsecond == 250000


@pytest.mark.parametrize("bad", ["2030-01-02T03:04:05", "2030-01-02", "not a date", ""])
def test_parse_rejects_naive_and_garbage(bad):
    with pytest.raises(ValueError):
        parse_datetime(bad)


def test_format_is_utc_seconds_z():
    dt = datetime(2030, 1, 2, 8, 4, 5, 999999, tzinfo=timezone(timedelta(hours=5)))
    assert format_datetime(dt) == "2030-01-02T03:04:05Z"


def test_format_rejects_naive():
    with pytest.raises(ValueError):
        format_datetime(datetime(2030, 1, 2))
