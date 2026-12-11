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


@pytest.mark.parametrize("good,expected", [
    ("2040-05-01T10:00:00Z", datetime(2040, 5, 1, 10, 0, 0, tzinfo=timezone.utc)),
    ("2040-05-01T10:00:00.123Z", datetime(2040, 5, 1, 10, 0, 0, 123000, tzinfo=timezone.utc)),
    ("2040-05-01T10:00:00+05:30", datetime(2040, 5, 1, 4, 30, 0, tzinfo=timezone.utc)),
    ("2040-05-01T05:00:00-05:00", datetime(2040, 5, 1, 10, 0, 0, tzinfo=timezone.utc)),
    ("2040-05-01T10:00:00.123456789Z", datetime(2040, 5, 1, 10, 0, 0, 123456, tzinfo=timezone.utc)),
    ("2040-05-01T10:00:00+18:00", datetime(2040, 4, 30, 16, 0, 0, tzinfo=timezone.utc)),
    ("2040-05-01T10:00:00-18:00", datetime(2040, 5, 2, 4, 0, 0, tzinfo=timezone.utc)),
    ("2040-05-01T10:00:00+14:00", datetime(2040, 4, 30, 20, 0, 0, tzinfo=timezone.utc)),
    ("2040-05-01T10:00:00-00:00", datetime(2040, 5, 1, 10, 0, 0, tzinfo=timezone.utc)),
])
def test_rfc3339_accepted(good, expected):
    assert parse_datetime(good) == expected


@pytest.mark.parametrize("bad", [
    "2040-05-01t10:00:00Z",
    "2040-05-01T10:00:00z",
    "2040-05-01 10:00:00Z",
    "2040-05-01T10:00Z",
    "2040-W18-2T10:00:00Z",
    "2040-05-01T10:00:00",
    "2040-05-01T10:00:00+0530",
    "2040-05-01T10:00:00+05",
    "2040-02-30T10:00:00Z",
    "0000-01-01T00:00:00Z",
    "20400501T100000Z",
    "2040-05-01T10:00:00.Z",
    "2040-05-01T10:00:00.1234567890Z",
    " 2040-05-01T10:00:00Z",
    "2040-05-01T10:00:00Z\n",
    "２０４０-05-01T10:00:00Z",
    "2040-05-01T10:00:00+18:01",
    "2040-05-01T10:00:00+23:59",
    "2040-05-01T10:00:00-18:01",
    "2040-05-01T10:00:00-23:59",
    "2040-05-01T10:00:00+05:60",
    "2040-05-01T10:00:00+05:99",
])
def test_rfc3339_rejected(bad):
    with pytest.raises(ValueError):
        parse_datetime(bad)


def test_booking_to_fleet_format_parses():
    dt = datetime(2040, 5, 1, 10, 0, 0, 999999, tzinfo=timezone.utc)
    assert parse_datetime(format_datetime(dt)) == dt.replace(microsecond=0)


def test_error_text_says_rfc_3339():
    with pytest.raises(ValueError, match="expected RFC 3339 with an offset"):
        parse_datetime("garbage")
