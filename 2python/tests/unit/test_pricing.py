from datetime import datetime, timedelta, timezone

import pytest

from booking_service.pricing import Item, Price, chosen_options, quote, validate_times

T0 = datetime(2030, 6, 1, 10, tzinfo=timezone.utc)
DAY = timedelta(days=1)
S = timedelta(seconds=1)


@pytest.mark.parametrize(
    "length, days",
    [(S, 1), (DAY, 1), (DAY + S, 2), (30 * DAY, 30), (30 * DAY + S, 31), (timedelta(microseconds=1), 1)],
    ids=["1s", "24h", "24h+1s", "30d", "30d+1s", "1us"],
)
def test_days_round_up_and_at_least_one(length, days):
    assert quote(1000, T0, T0 + length).days == days


def test_price_fields():
    assert quote(4500, T0, T0 + 3 * DAY) == Price(days=3, daily_rate_cents=4500, subtotal_cents=13500, tax_cents=1114, total_cents=14614,
                                                       items=(Item("RENTAL", 13500), Item("TAX", 1114)))


def test_the_airport_fee_is_a_line_of_its_own_and_taxed():
    p = quote(5000, T0, T0 + 2 * DAY, airport_fee_cents=2500)
    assert (p.subtotal_cents, p.tax_cents, p.total_cents) == (10000, 1031, 13531)  # 12500 * 8.25% = 1031.25
    assert p.items == (Item("RENTAL", 10000), Item("AIRPORT_FEE", 2500), Item("TAX", 1031))


def test_options_are_per_day_and_in_the_order_of_the_list():
    p = quote(5000, T0, T0 + 2 * DAY, options=chosen_options([("EXTRA_DRIVER", 2), ("INSURANCE", 1)]))
    assert p.items[1:-1] == (Item("OPTION", 3000, "INSURANCE", 1), Item("OPTION", 4800, "EXTRA_DRIVER", 2))
    assert (p.subtotal_cents, p.tax_cents, p.total_cents) == (10000, 1469, 19269)  # 17800 * 8.25% = 1468.5


@pytest.mark.parametrize("bad", [[("GPS", 1)], [("INSURANCE", 2)], [("CHILD_SEAT", 0)], [("CHILD_SEAT", -1)], [("CHILD_SEAT", 1), ("CHILD_SEAT", 1)]], ids=str)
def test_impossible_options(bad):
    with pytest.raises(ValueError):
        chosen_options(bad)


def test_half_cent_rounds_up():
    # 200 * 8.25% = 16.5 -> 17; 600 * 8.25% = 49.5 -> 50
    assert quote(200, T0, T0 + DAY).tax_cents == 17
    assert quote(300, T0, T0 + 2 * DAY).tax_cents == 50
    assert quote(199, T0, T0 + DAY).tax_cents == 16  # 16.4175 -> 16


NOW = T0 - DAY


@pytest.mark.parametrize(
    "pickup, ret, code",
    [
        (T0, T0, "INVALID_DATES"),
        (T0, T0 - S, "INVALID_DATES"),
        (NOW - S, NOW + DAY, "PICKUP_IN_PAST"),
        (T0, T0 + 30 * DAY + S, "RENTAL_TOO_LONG"),
        (T0, T0 + 30 * DAY, None),
        (NOW, NOW + DAY, None),  # pickup exactly now is allowed
    ],
)
def test_time_rules(pickup, ret, code):
    assert validate_times(pickup, ret, NOW) == code


def test_time_rules_order():
    past = NOW - 10 * DAY
    assert validate_times(past, past - S, NOW) == "INVALID_DATES"  # invalid and in the past
    assert validate_times(past, past + 31 * DAY, NOW) == "PICKUP_IN_PAST"  # in the past and too long
