"""Quote and time rules (Design Doc 4.5). Pure functions: the caller passes `now`."""
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from types import MappingProxyType

DAY = timedelta(days=1)
MAX_RENTAL = timedelta(days=30)


@dataclass(frozen=True)
class Option:
    code: str
    name: str
    daily_price_cents: int
    max_quantity: int


OPTIONS = (Option("INSURANCE", "Insurance", 1500, 1), Option("CHILD_SEAT", "Child seat", 900, 3), Option("EXTRA_DRIVER", "Extra driver", 1200, 3))


def chosen_options(given: Iterable[tuple[str, int]]) -> dict[str, int]:
    """Code to quantity; ValueError for an unknown code, one that is given twice, or a quantity that is not possible."""
    most = {o.code: o.max_quantity for o in OPTIONS}
    chosen: dict[str, int] = {}
    for code, quantity in given:
        if code in chosen or not 1 <= quantity <= most.get(code, 0):
            raise ValueError(code)
        chosen[code] = quantity
    return chosen


@dataclass(frozen=True)
class Item:
    """One line of the price (P7). `kind` is a LineItemKind enum name of contracts/graphql/booking.graphqls, which has the rules."""

    kind: str
    amount_cents: int
    option_code: str | None = None
    quantity: int = 1


@dataclass(frozen=True)
class Price:
    days: int
    daily_rate_cents: int
    subtotal_cents: int
    tax_cents: int
    total_cents: int
    items: tuple[Item, ...]


def validate_times(pickup_at: datetime, return_at: datetime, now: datetime) -> str | None:
    """The error code of the first broken rule, in the contract's order; None when the times are fine."""
    if return_at <= pickup_at:
        return "INVALID_DATES"
    if pickup_at < now:
        return "PICKUP_IN_PAST"
    if return_at - pickup_at > MAX_RENTAL:
        return "RENTAL_TOO_LONG"
    return None


def percent(cents: int, basis_points: int) -> int:
    return (cents * basis_points + 5000) // 10000  # half up, integers only


ONE_WAY_FEE = 7500
TAX = 825  # 8.25 %


def _discount(days: int, rental_cents: int) -> Item:
    """Card D3: 10 % of the whole rental from 7 days on, 20 % from 28 days on."""
    if days >= 28:
        return Item("MONTHLY_DISCOUNT", -percent(rental_cents, 2000))
    return Item("WEEKLY_DISCOUNT", -percent(rental_cents, 1000) if days >= 7 else 0)


def quote(daily_rate_cents: int, pickup_at: datetime, return_at: datetime, *, options: Mapping[str, int] = MappingProxyType({}),
          one_way_fee_cents: int = 0, airport_fee_cents: int = 0) -> Price:
    """`options`: code to quantity, as chosen_options gives them."""
    days = max(1, -((pickup_at - return_at) // DAY))  # ceil of a timedelta ratio, exact
    subtotal = days * daily_rate_cents
    items = [Item("RENTAL", subtotal), _discount(days, subtotal),
             *(Item("OPTION", days * o.daily_price_cents * options[o.code], o.code, options[o.code]) for o in OPTIONS if o.code in options),
             Item("ONE_WAY_FEE", one_way_fee_cents), Item("AIRPORT_FEE", airport_fee_cents)]
    before_tax = sum(i.amount_cents for i in items)
    tax = percent(before_tax, TAX)  # card D6: on everything, after the discount
    shown = tuple(i for i in items if i.kind == "RENTAL" or i.amount_cents)
    return Price(days, daily_rate_cents, subtotal, tax, before_tax + tax, (*shown, Item("TAX", tax)))
