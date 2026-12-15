import pytest

from sequoia_common.ids import parse_id


@pytest.mark.parametrize("good,expected", [("0", 0), ("7", 7), ("10", 10), ("9223372036854775807", 2**63 - 1)])
def test_canonical_ids(good, expected):
    assert parse_id(good) == expected


@pytest.mark.parametrize("bad", ["007", "00", "+7", " 7", "7 ", "7.0", "-1", "", "abc", "9223372036854775808", "٧", "7\n", "9" * 20, "9" * 4301, "9" * 5000])
def test_non_canonical_ids_are_not_found(bad):
    assert parse_id(bad) is None
