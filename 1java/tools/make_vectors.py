"""Writes the test vectors the Java `common` tests check, from the Python reference functions.

Run from the repo root after changing an input list or the Python behaviour, then commit the JSON:
    python 1java/tools/make_vectors.py
Output: 1java/common/src/test/resources/vectors/{datetime,ids}.json and
        1java/booking-service/src/test/resources/vectors/{quote,transitions}.json
"""
import asyncio
import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "2python"))

from booking_service import models, schema as booking_schema  # noqa: E402
from booking_service.db import init_db, make_engine, make_session_factory  # noqa: E402
from booking_service.pricing import quote, validate_times  # noqa: E402
from sequoia_common.ids import parse_id  # noqa: E402
from sequoia_common.scalars import format_datetime, parse_datetime  # noqa: E402

OUT = ROOT / "1java/common/src/test/resources/vectors"
BOOKING_OUT = ROOT / "1java/booking-service/src/test/resources/vectors"
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)

DATETIME_INPUTS = [
    # plain, Z vs offsets
    "2040-05-01T10:00:00Z", "2040-05-01T10:00:00+00:00", "2040-05-01T10:00:00-00:00",
    "2040-05-01T10:00:00+05:30", "2040-05-01T10:00:00-08:00", "2040-05-01T00:30:00+01:00",
    # offsets at and beyond 18 hours, bad minutes
    "2040-05-01T10:00:00+18:00", "2040-05-01T10:00:00-18:00", "2040-05-01T10:00:00+18:01",
    "2040-05-01T10:00:00-18:01", "2040-05-01T10:00:00+17:59", "2040-05-01T10:00:00+23:59",
    "2040-05-01T10:00:00+19:00", "2040-05-01T10:00:00+05:60", "2040-05-01T10:00:00+05:99",
    "2040-05-01T10:00:00+24:00", "2040-05-01T10:00:00+99:00",
    # fractions: 1 to 9 digits accepted, 10 rejected, extra digits truncated not rounded
    "2040-05-01T10:00:00.5Z", "2040-05-01T10:00:00.123456Z", "2040-05-01T10:00:00.1234567Z",
    "2040-05-01T10:00:00.999999999Z", "2040-05-01T10:00:00.9999999999Z", "2040-05-01T10:00:00.Z",
    "2040-05-01T23:59:59.999999999+00:00", "2040-05-01T10:00:00,5Z",
    # leap seconds and out-of-range fields
    "2016-12-31T23:59:60Z", "2040-05-01T24:00:00Z", "2040-05-01T23:60:00Z", "2040-13-01T10:00:00Z",
    "2040-00-01T10:00:00Z", "2040-05-00T10:00:00Z", "2040-02-30T10:00:00Z", "2040-02-29T10:00:00Z",
    "2041-02-29T10:00:00Z", "2000-02-29T00:00:00Z", "1900-02-29T00:00:00Z", "2040-04-31T00:00:00Z",
    # year range: 0000 rejected, offsets that push the UTC instant past year 1 or 9999
    "0000-01-01T00:00:00Z", "0001-01-01T00:00:00Z", "0001-01-01T00:00:00+01:00",
    "0001-01-01T00:00:00-01:00", "9999-12-31T23:59:59Z", "9999-12-31T23:00:00-01:00",
    "9999-12-31T23:00:00+01:00", "0999-06-15T12:00:00Z", "1969-12-31T23:59:59Z", "1970-01-01T00:00:00Z",
    # shapes that are not RFC 3339 as this project reads it
    "garbage", "", "2040-05-01T10:00:00", "2040-05-01t10:00:00Z", "2040-05-01T10:00:00z",
    "2040-05-01 10:00:00Z", "2040-05-01T10:00Z", "2040-05-01T10:00:00+0530", "2040-05-01T10:00:00+05",
    "2040-5-01T10:00:00Z", "40-05-01T10:00:00Z", "+2040-05-01T10:00:00Z", "12040-05-01T10:00:00Z",
    " 2040-05-01T10:00:00Z", "2040-05-01T10:00:00Z ", "2040-05-01T10:00:00Z\n", "2040-05-01T10:00:00ZZ",
    "2040-05-01T10:00:00+05:30:00", "2040-05-01T10:00:00GMT", "2040-05-01T10:00:00UTC",
    "2040-05-01", "10:00:00Z", "2040-05-01T1:00:00Z", "2040-05-01T10:00:00.+00:00",
    "２０４０-05-01T10:00:00Z", "2040-05-01T10:00:00−05:00", "2040-05-01T10:00:00.١Z",
]

# Instants (microseconds since the epoch) for the output side alone.
FORMAT_MICROS = [
    0, 1, 999_999, 1_000_000, -1, -1_000_000, 2_219_565_600_000_000, 2_219_565_600_999_999,
    -62_135_596_800_000_000,  # 0001-01-01T00:00:00Z
    253_402_300_799_999_999,  # 9999-12-31T23:59:59.999999Z
    -30_610_224_000_000_000,  # 1000-01-01
    -30_610_224_000_000_001,  # 0999-12-31T23:59:59.999999Z
    951_782_400_000_000,      # 2000-02-29
]

ID_INPUTS = [
    "0", "1", "7", "42", "1000", "9223372036854775807", "9223372036854775808", "9223372036854775806",
    "99999999999999999999", "18446744073709551616", "1" + "0" * 18, "1" + "0" * 19, "9" * 4400,
    "00", "007", "01", "-0", "-1", "-7", "+7", "+0", " 7", "7 ", "\t7", "7\n", "7.0", "7e0", "0x7",
    "1_000", "1,000", "", " ", "abc", "seven", "٧", "７", "¹", "-9223372036854775808", "0" * 19, "0" * 20,
]

QUOTE_NOW = "2030-01-01T00:00:00Z"
# (pickup, return) pairs; each is run with several daily rates.
QUOTE_RANGES = [
    # day counts: ceil(hours / 24), at least 1
    ("2030-06-01T10:00:00Z", "2030-06-01T10:00:01Z"), ("2030-06-01T10:00:00Z", "2030-06-01T11:00:00Z"),
    ("2030-06-01T10:00:00Z", "2030-06-02T09:59:59Z"), ("2030-06-01T10:00:00Z", "2030-06-02T10:00:00Z"),
    ("2030-06-01T10:00:00Z", "2030-06-02T10:00:01Z"), ("2030-06-01T10:00:00Z", "2030-06-03T10:00:00Z"),
    ("2030-06-01T10:00:00Z", "2030-06-04T11:00:00Z"),  # 73 h = 4 days
    ("2030-06-01T10:00:00Z", "2030-06-04T10:00:00Z"),  # 72 h = 3 days
    ("2030-06-01T10:00:00Z", "2030-06-30T10:00:00Z"), ("2030-06-01T10:00:00Z", "2030-07-01T09:59:59Z"),
    # the 30 day limit: 720 h is allowed, one second more is not, 721 h is not
    ("2030-06-01T10:00:00Z", "2030-07-01T10:00:00Z"), ("2030-06-01T10:00:00Z", "2030-07-01T10:00:01Z"),
    ("2030-06-01T10:00:00Z", "2030-07-01T11:00:00Z"), ("2030-06-01T10:00:00Z", "2031-06-01T10:00:00Z"),
    # real hours across a daylight-saving change (Los Angeles: spring forward 2030-03-10, fall back 2030-11-03)
    ("2030-03-10T00:00:00-08:00", "2030-03-11T00:00:00-07:00"),  # 23 h = 1 day
    ("2030-03-09T12:00:00-08:00", "2030-03-10T12:00:00-07:00"),  # 23 h = 1 day
    ("2030-03-09T12:00:00-08:00", "2030-03-10T13:00:00-07:00"),  # 24 h = 1 day
    ("2030-03-09T12:00:00-08:00", "2030-03-10T14:00:00-07:00"),  # 25 h = 2 days
    ("2030-11-03T00:00:00-07:00", "2030-11-04T00:00:00-08:00"),  # 25 h = 2 days
    ("2030-11-02T12:00:00-07:00", "2030-11-03T12:00:00-08:00"),  # 25 h = 2 days
    ("2030-11-02T12:00:00-07:00", "2030-11-03T11:00:00-08:00"),  # 24 h = 1 day
    ("2030-03-30T12:00:00+01:00", "2030-03-31T12:00:00+02:00"),  # Europe, 23 h
    # offsets, fractions (the API drops them), the extreme offsets
    ("2030-06-01T15:30:00+05:30", "2030-06-02T10:00:00Z"), ("2030-06-01T10:00:00Z", "2030-06-02T10:00:00-05:30"),
    ("2030-06-01T10:00:00.9Z", "2030-06-02T10:00:00.1Z"), ("2030-06-01T10:00:00.1Z", "2030-06-02T10:00:00.9Z"),
    ("2030-06-01T10:00:00.999999Z", "2030-06-01T10:00:01.000001Z"),
    ("2030-06-02T04:00:00+18:00", "2030-06-02T10:00:00-18:00"),
    # rules in the contract's order: INVALID_DATES, PICKUP_IN_PAST, RENTAL_TOO_LONG
    ("2030-06-01T10:00:00Z", "2030-06-01T10:00:00Z"), ("2030-06-01T10:00:00Z", "2030-06-01T09:59:59Z"),
    ("2030-06-01T10:00:00.9Z", "2030-06-01T10:00:00.1Z"),  # equal after the fractions are dropped
    ("2029-06-01T10:00:00Z", "2029-06-01T10:00:00Z"), ("2029-06-01T10:00:00Z", "2029-05-31T10:00:00Z"),
    ("2029-12-31T23:59:59Z", "2030-01-02T00:00:00Z"), ("2030-01-01T00:00:00Z", "2030-01-02T00:00:00Z"),
    ("2029-12-31T23:59:59.9Z", "2030-01-02T00:00:00Z"),  # the fraction is dropped, still before now
    ("2029-06-01T10:00:00Z", "2030-06-01T10:00:00Z"), ("2029-12-31T00:00:00Z", "2031-01-01T00:00:00Z"),
    ("2030-01-01T00:00:00Z", "2030-01-31T00:00:00Z"), ("2030-01-01T00:00:00Z", "2030-01-31T00:00:01Z"),
]
# 0 and 1 cent, every rate that rounds a half cent, a typical rate, the largest 32-bit rate.
QUOTE_RATES = [0, 1, 2, 3, 4, 5, 6, 7, 11, 12, 13, 19, 20, 39, 40, 41, 3999, 4999, 5000, 5001, 12345, 2147483647]

TRANSITION_PICKUP = "2030-06-01T10:00:00Z"
TRANSITION_NOW_OFFSETS = [-86400, -3600, -1, 0, 1, 3600, 86400]  # seconds from pickup to "now"
ALICE, BOB = "1", "2"


def micros(value: datetime) -> int:
    return (value - EPOCH) // timedelta(microseconds=1)


def datetime_vectors() -> dict:
    parse = []
    for text in DATETIME_INPUTS:
        try:
            value = parse_datetime(text)
        except ValueError as e:
            parse.append({"input": text, "ok": False, "message": str(e)})
            continue
        parse.append({"input": text, "ok": True, "epochMicros": micros(value), "output": format_datetime(value)})
    formats = [{"epochMicros": m, "output": format_datetime(EPOCH + timedelta(microseconds=m))} for m in FORMAT_MICROS]
    return {"parse": parse, "format": formats}


def id_vectors() -> list:
    return [{"input": text, "output": parse_id(text)} for text in ID_INPUTS]


def quote_vectors() -> list:
    """The API's steps: parse, drop the fraction, validate_times, then quote (booking_service/schema.py `_price`)."""
    now = parse_datetime(QUOTE_NOW)
    out = []
    for pickup, ret in QUOTE_RANGES:
        p, r = parse_datetime(pickup).replace(microsecond=0), parse_datetime(ret).replace(microsecond=0)
        code = validate_times(p, r, now)
        for rate in QUOTE_RATES if code is None else QUOTE_RATES[:1]:
            vector = {"dailyRateCents": rate, "pickupAt": pickup, "returnAt": ret, "now": QUOTE_NOW, "error": code}
            if code is None:
                price = quote(rate, p, r)
                vector.update(days=price.days, subtotalCents=price.subtotal_cents, taxCents=price.tax_cents,
                              totalCents=price.total_cents)
            out.append(vector)
    return out


class _Fleet:
    async def release_hold(self, reservation_id):
        pass


async def _cancel_outcome(factory, status: str, row_customer: str, caller: str, code_known: bool, now_offset: int) -> dict:
    """Runs the real cancelReservation resolver against a row; the outcome is the error code or the new status."""
    pickup = parse_datetime(TRANSITION_PICKUP)
    async with factory() as session:
        session.add(models.Reservation(
            id="r1", confirmation_code="SQ-ABC234", vehicle_id="1", customer_id=row_customer, pickup_at=pickup,
            return_at=pickup + timedelta(days=2), status=status, days=2, daily_rate_cents=5000, subtotal_cents=10000,
            tax_cents=825, total_cents=10825, created_at=pickup - timedelta(days=30)))
        await session.commit()
    ctx = {"session_factory": factory, "fleet": _Fleet(), "customer_id": caller,
           "clock": lambda: pickup + timedelta(seconds=now_offset)}
    query = "mutation($c: String!) { cancelReservation(confirmationCode: $c) { status } }"
    result = await booking_schema.schema.execute(
        query, variable_values={"c": "SQ-ABC234" if code_known else "SQ-NOPE22"}, context_value=ctx)
    if result.errors:
        return {"error": result.errors[0].extensions["code"]}
    return {"status": result.data["cancelReservation"]["status"]}


def transition_vectors() -> list:
    out = []

    async def run():
        for status in ("CONFIRMED", "CANCELLED"):
            for row_customer, caller in ((ALICE, ALICE), (ALICE, BOB)):
                for code_known in (True, False):
                    for offset in TRANSITION_NOW_OFFSETS:
                        with tempfile.TemporaryDirectory() as tmp:
                            engine = make_engine(f"sqlite+aiosqlite:///{Path(tmp, 'booking.db').as_posix()}")
                            await init_db(engine)
                            outcome = await _cancel_outcome(make_session_factory(engine), status, row_customer, caller, code_known, offset)
                            await engine.dispose()
                        out.append({"status": status, "rowCustomer": row_customer, "caller": caller, "codeKnown": code_known,
                                    "pickupAt": TRANSITION_PICKUP, "nowOffsetSeconds": offset, "outcome": outcome})

    asyncio.run(run())
    return out


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    BOOKING_OUT.mkdir(parents=True, exist_ok=True)
    for directory, name, data in ((OUT, "datetime", datetime_vectors()), (OUT, "ids", id_vectors()),
                                  (BOOKING_OUT, "quote", quote_vectors()), (BOOKING_OUT, "transitions", transition_vectors())):
        path = directory / f"{name}.json"
        path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
