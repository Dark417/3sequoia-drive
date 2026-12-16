"""Writes the test vectors the Java `common` tests check, from the Python reference functions.

Run from the repo root after changing an input list or the Python behaviour, then commit the JSON:
    python 1java/tools/make_vectors.py
Output: 1java/common/src/test/resources/vectors/{datetime,ids}.json and
        1java/booking-service/src/test/resources/vectors/{quote,transitions,late_fee}.json
        1java/local-cache/src/test/resources/vectors/{counters,http}.json
        1java/api-gateway/src/test/resources/vectors/{tokens,http,ratelimit}.json
"""
import asyncio
import base64
import hashlib
import hmac
import json
import random
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "2python"))

from booking_service import models, schema as booking_schema  # noqa: E402
from booking_service.db import init_db, make_engine, make_session_factory  # noqa: E402
from booking_service.pricing import quote, validate_times  # noqa: E402
import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from local_cache.main import create_app  # noqa: E402
from sequoia_common.ids import parse_id  # noqa: E402
from sequoia_common.late_fee import late_fee_cents  # noqa: E402
from sequoia_common.ratelimit import Rule, SlidingWindowLog  # noqa: E402
from sequoia_common.scalars import format_datetime, parse_datetime  # noqa: E402

OUT = ROOT / "1java/common/src/test/resources/vectors"
BOOKING_OUT = ROOT / "1java/booking-service/src/test/resources/vectors"
CACHE_OUT = ROOT / "1java/local-cache/src/test/resources/vectors"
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
    # the discounts begin on the 7th and the 28th day; a started day counts
    ("2030-06-01T10:00:00Z", "2030-06-07T10:00:00Z"), ("2030-06-01T10:00:00Z", "2030-06-07T10:00:01Z"),
    ("2030-06-01T10:00:00Z", "2030-06-08T10:00:00Z"), ("2030-06-01T10:00:00Z", "2030-06-28T10:00:00Z"),
    ("2030-06-01T10:00:00Z", "2030-06-28T10:00:01Z"), ("2030-06-01T10:00:00Z", "2030-06-29T10:00:00Z"),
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
                              totalCents=price.total_cents, items={i.kind: i.amount_cents for i in price.items})
            out.append(vector)
    return out


class _Fleet:
    async def release_hold(self, hold, timeout):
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
    ctx = {"session_factory": factory, "fleet": _Fleet(), "customer_id": caller, "payments": None,  # a row without a card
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


def _scenario(name: str, steps: list) -> dict:
    """Runs (key, [[limit, window_ms], ...], now) steps through the real SlidingWindowLog."""
    log = SlidingWindowLog()
    out = []
    for key, rules, now in steps:
        d = log.record_and_allow(key, [Rule(limit, window) for limit, window in rules], now)
        out.append([key, rules, now, d.allowed, d.retry_after_ms, len(log._logs)])  # key, rules, now, then the outcome
    return {"name": name, "steps": out}


def counter_vectors() -> list:
    r1, r3 = [[1, 1000]], [[3, 1000]]
    hand = [
        ("boundary", [("k", r1, 5000), ("k", r1, 5999), ("k", r1, 6000)]),
        ("latest retry of violated rules", [("k", [[2, 10000], [1, 1000]], 0), ("k", [[2, 10000], [1, 1000]], 1000),
                                            ("k", [[2, 10000], [1, 1000]], 1500)]),
        ("more stamps than the limit", [("k", r3, 0), ("k", r3, 100), ("k", r3, 200), ("k", r1, 300)]),
        ("no rules", [("k", [], 0), ("k", r1, 0), ("k", [], 1)]),
        ("longest window changes", [("k", [[100, 1000], [100, 3000]], t) for t in range(0, 5000, 500)]
         + [("k", [[1, 500]], 5000), ("k", [[2, 100]], 5000)]),
        ("idle keys swept", [(f"idle{i}", r1, 0) for i in range(200)] + [("busy", [[1000, 1000]], 5000)] * 300),
        ("one-off keys swept beside a live key", [("alive", [[10, 60000]], 0)]
         + [(f"once-{now}", [[10, 1000]], now) for now in range(1, 2500)]),
        ("time going backwards", [("k", r1, 5000), ("k", r1, 4000), ("k", r1, 6000), ("k", r1, 5500)]),
        ("huge numbers", [("k", [[10**30, 10**30]], 0), ("k", [[1, 10**15]], 1), ("k", [[1, 10**15]], 2)]),
    ]
    out = [_scenario(name, steps) for name, steps in hand]
    for seed in range(12):
        rnd = random.Random(seed)
        pool = rnd.choice([1, 3, 12, 80])
        rule_sets = [[[rnd.randint(1, 6), rnd.choice([50, 200, 1000, 5000])] for _ in range(rnd.randint(1, 3))]
                     for _ in range(5)] + [[]]
        now, steps = rnd.randint(0, 10**6), []
        for i in range(500):
            now += rnd.choice([0, 0, 1, 7, 40, 300, 2500])
            key = f"u{rnd.randrange(pool)}" if rnd.random() < 0.8 else f"one-{seed}-{i}"
            steps.append((key, rnd.choice(rule_sets), now))
        out.append(_scenario(f"random seed {seed}", steps))
    return out


_VALID = {"key": "k", "rules": [{"limit": 2, "window_ms": 1000}]}
_JSON = {"content-type": "application/json"}


def _http_cases() -> list:
    """(name, [(method, path, headers, body bytes or None), ...]); every case runs on a fresh app with the clock at 1000."""
    def post(body, headers=_JSON, path="/v1/record"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        return ("POST", path, headers, data)

    def raw(text, headers=_JSON):
        return post(text.encode("utf-8"), headers)

    def rules(*r):
        return {"key": "k", "rules": [{"limit": a, "window_ms": b} for a, b in r]}

    cases = [
        ("healthz", [("GET", "/healthz", {}, None)]),
        ("allow then refuse", [post(rules((2, 1000)))] * 3),
        ("two rules, retry is the later", [post(rules((1, 1000), (5, 60000)))] * 2),
        ("unknown fields ignored", [raw('{"key":"k","x":1,"rules":[{"limit":1,"window_ms":5,"y":null}]}')]),
        ("duplicate keys last wins", [raw('{"key":"a","key":"k","rules":[{"limit":1,"window_ms":5}]}')]),
        ("vnd json", [post(rules((1, 5)), {"content-type": "application/vnd.api+json"})]),
        ("json with charset", [post(rules((1, 5)), {"content-type": "application/json; charset=latin-1"})]),
        ("query string ignored", [post(rules((1, 5)), path="/v1/record?x=1")]),
        ("huge integers", [post(rules((10**30, 10**30)))]),
        ("key of 256 chars", [post({"key": "é" * 256, "rules": rules((1, 5))["rules"]})]),
        ("key of 257 chars", [post({"key": "é" * 257, "rules": rules((1, 5))["rules"]})]),
        ("key of 256 astral chars", [post({"key": "\U0001F600" * 256, "rules": rules((1, 5))["rules"]})]),
        ("key of 257 astral chars", [post({"key": "\U0001F600" * 257, "rules": rules((1, 5))["rules"]})]),
        ("empty key", [post({"key": "", "rules": rules((1, 5))["rules"]})]),
        ("null key", [post({"key": None, "rules": rules((1, 5))["rules"]})]),
        ("int key", [post({"key": 5, "rules": rules((1, 5))["rules"]})]),
        ("no fields", [post({})]),
        ("no rules field", [post({"key": "k"})]),
        ("empty rules", [post({"key": "k", "rules": []})]),
        ("8 rules", [post({"key": "k", "rules": rules(*[(1, 5)] * 8)["rules"]})]),
        ("9 rules", [post({"key": "k", "rules": rules(*[(1, 5)] * 9)["rules"]})]),
        ("9 bad rules", [post({"key": "k", "rules": [{"limit": 0, "window_ms": 1}] * 9})]),
        ("rules not a list", [post({"key": "k", "rules": {"limit": 1}})]),
        ("rules null", [post({"key": "k", "rules": None})]),
        ("rule is a number", [post({"key": "k", "rules": [3]})]),
        ("rule is null", [post({"key": "k", "rules": [None]})]),
        ("missing window_ms", [post({"key": "k", "rules": [{"limit": 1}]})]),
        ("float and string numbers", [post({"key": "k", "rules": [{"limit": 1.0, "window_ms": "10"}]})]),
        ("exponent number", [raw('{"key":"k","rules":[{"limit":1e2,"window_ms":10}]}')]),
        ("bool and zero", [post({"key": "k", "rules": [{"limit": True, "window_ms": 0}]})]),
        ("negative", [post({"key": "k", "rules": [{"limit": -1, "window_ms": -5}]})]),
        ("null numbers", [post({"key": "k", "rules": [{"limit": None, "window_ms": None}]})]),
        ("bad key and bad rule", [post({"key": 5, "rules": [{"limit": 1}]})]),
        ("truncated json", [raw('{"key":"k","rules":[{"limit":1,"window_ms":10}]')]),
        ("not json", [raw("{bad")]),
        ("trailing garbage", [raw('{"key":"k","rules":[{"limit":1,"window_ms":10}]} x')]),
        ("empty body", [raw("")]),
        ("white space body", [raw("  \n")]),
        ("empty body, no content type", [post(b"", {})]),
        ("json array", [raw("[]")]),
        ("json null", [raw("null")]),
        ("json string", [raw('"x"')]),
        ("json number", [raw("5")]),
        ("text/plain body", [post(rules((1, 5)), {"content-type": "text/plain"})]),
        ("no content type", [post(rules((1, 5)), {})]),
        ("form content type", [post(rules((1, 5)), {"content-type": "application/x-www-form-urlencoded"})]),
        ("GET record", [("GET", "/v1/record", {}, None)]),
        ("PUT record", [("PUT", "/v1/record", {}, b"{}")]),
        ("OPTIONS record", [("OPTIONS", "/v1/record", {}, None)]),
        ("POST healthz", [("POST", "/healthz", {}, b"{}")]),
        ("DELETE healthz", [("DELETE", "/healthz", {}, None)]),
        ("trailing slash record", [post(rules((1, 5)), path="/v1/record/")]),
        ("trailing slash healthz", [("GET", "/healthz/", {}, None)]),
        ("trailing slash with query", [("GET", "/healthz/?a=1", {}, None)]),
        ("root", [("GET", "/", {}, None)]),
        ("docs", [("GET", "/docs", {}, None)]),
        ("openapi", [("GET", "/openapi.json", {}, None)]),
        ("unknown", [("GET", "/v1/other", {}, None)]),
        ("unknown trailing slash", [("GET", "/v1/other/", {}, None)]),
        ("POST unknown", [("POST", "/v1/other", {}, b"{}")]),
        ("record under v2", [post(rules((1, 5)), path="/v2/record")]),
    ]
    return cases


def http_vectors() -> list:
    out = []
    for name, steps in _http_cases():
        client = TestClient(create_app(lambda: 1000), follow_redirects=False, raise_server_exceptions=False)
        results = []
        for method, path, headers, body in steps:
            r = client.request(method, path, headers=headers, content=body)
            item = {"method": method, "path": path, "headers": headers, "status": r.status_code,
                    "allow": r.headers.get("allow"), "contentType": r.headers.get("content-type")}
            if body is not None:
                try:
                    item["body"] = body.decode("utf-8")
                except UnicodeDecodeError:
                    item["bodyBase64"] = base64.b64encode(body).decode()
            loc = r.headers.get("location")
            if loc:
                item["location"] = loc.removeprefix("http://testserver")
            if r.status_code == 422:
                # type, loc and msg; `input` and `ctx` are not compared. A JSON syntax error is checked by its type only.
                item["errors"] = [{"type": e["type"], "loc": e["loc"] if e["type"] != "json_invalid" else None,
                                   "msg": e["msg"]} for e in r.json()["detail"]]
            elif r.content:
                item["response"] = r.json()
            results.append(item)
        out.append({"name": name, "steps": results})
    return out


# --- api-gateway: edge tokens and the edge's own HTTP answers -------------------------------------
TOKEN_SECRET = "edge-test-secret-" + "x" * 32
TOKEN_NOW = datetime(2040, 1, 1, 0, 0, 0, 500000, tzinfo=timezone.utc)  # 2208988800.5


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _token(header=None, payload=None, key: str = TOKEN_SECRET, sig: str | None = None) -> str:
    """A compact JWS from raw parts: dicts become compact JSON, str is used as the JSON text, bytes as they are."""
    def raw(part):
        if isinstance(part, dict):
            return json.dumps(part, separators=(",", ":")).encode()
        return part.encode() if isinstance(part, str) else part
    signing_input = _b64(raw({"alg": "HS256", "typ": "JWT"} if header is None else header)) + "." + _b64(raw(payload))
    if sig is None:
        sig = _b64(hmac.new(key.encode(), signing_input.encode(), hashlib.sha256).digest())
    return signing_input + "." + sig


def _sign(signing_input: str, key: str = TOKEN_SECRET, digest: str = "sha256") -> str:
    return _b64(hmac.new(key.encode(), signing_input.encode(), getattr(hashlib, digest)).digest())


def token_vectors() -> list:
    """Authorization header -> the `sub` 2python's api-gateway accepts (bearer + verify_token), at TOKEN_NOW."""
    from sequoia_common.auth import bearer, verify_token
    now = 2208988800
    iat = now - 10
    ok = {"sub": "7", "iat": iat, "exp": iat + 86400}
    good = _token(payload=ok)
    h, p, s = good.split(".")

    def claims(**kw):
        out = dict(ok)
        for k, v in kw.items():
            if v is ...:
                out.pop(k)
            else:
                out[k] = v
        return out

    def hdr(**kw):
        out = {"alg": "HS256", "typ": "JWT"}
        for k, v in kw.items():
            if v is ...:
                out.pop(k)
            else:
                out[k] = v
        return out

    flipped = s[:-1] + ("B" if s[-1] != "B" else "C")
    cases = [
        ("valid", f"Bearer {good}"),
        ("lower case scheme", f"bearer {good}"), ("upper case scheme", f"BEARER {good}"), ("mixed case", f"BeArEr {good}"),
        ("no scheme", good), ("two spaces", f"Bearer  {good}"), ("trailing space", f"Bearer {good} "),
        ("tab", f"Bearer\t{good}"), ("scheme only", "Bearer"), ("scheme and space", "Bearer "), ("empty", ""),
        ("basic", "Basic dXNlcjpwYXNz"), ("nbsp after token", f"Bearer {good}\xa0"), ("nel after token", f"Bearer {good}\x85"),
        ("latin-1 letter in token", f"Bearer {good}\xe9"), ("token and more", f"Bearer {good} x"),
        ("garbage", "Bearer garbage"), ("one dot", f"Bearer {h}.{p}"), ("four parts", f"Bearer {good}.{s}"),
        ("other secret", "Bearer " + _token(payload=ok, key="another-secret-" + "y" * 32)),
        ("signature flipped", f"Bearer {h}.{p}.{flipped}"),
        ("signature truncated", f"Bearer {h}.{p}.{s[:-2]}"), ("signature empty", f"Bearer {h}.{p}."),
        ("signature padded", f"Bearer {good}="), ("signature padded twice", f"Bearer {good}=="),
        ("signature not canonical", f"Bearer {h}.{p}.{s[:-1]}{chr(ord(s[-1]) + 1) if s[-1] not in 'z9_-' else 'A'}"),
        ("plus in signature", f"Bearer {h}.{p}.{s[:-1]}+"), ("slash in signature", f"Bearer {h}.{p}.{s[:-1]}/"),
        ("payload swapped", f"Bearer {h}.{_b64(json.dumps(claims(sub='8'), separators=(',', ':')).encode())}.{s}"),
        ("alg none", "Bearer " + _token(header={"alg": "none"}, payload=ok, sig="")),
        ("alg none with signature", "Bearer " + _token(header={"alg": "none"}, payload=ok)),
        ("alg HS512", "Bearer " + (lambda si: si + "." + _sign(si, digest="sha512"))(_b64(b'{"alg":"HS512"}') + "." + p)),
        ("alg HS384 signed 256", "Bearer " + _token(header={"alg": "HS384"}, payload=ok)),
        ("alg lower case", "Bearer " + _token(header={"alg": "hs256"}, payload=ok)),
        ("alg missing", "Bearer " + _token(header=hdr(alg=...), payload=ok)),
        ("alg null", "Bearer " + _token(header=hdr(alg=None), payload=ok)),
        ("alg list", "Bearer " + _token(header=hdr(alg=["HS256"]), payload=ok)),
        ("alg duplicate last wins", "Bearer " + _token(header='{"alg":"none","alg":"HS256"}', payload=ok)),
        ("alg duplicate last loses", "Bearer " + _token(header='{"alg":"HS256","alg":"none"}', payload=ok)),
        ("header with spaces", "Bearer " + _token(header=' { "alg" : "HS256" } ', payload=ok)),
        ("typ missing", "Bearer " + _token(header=hdr(typ=...), payload=ok)),
        ("typ other", "Bearer " + _token(header=hdr(typ="foo"), payload=ok)),
        ("kid string", "Bearer " + _token(header=hdr(kid="k1"), payload=ok)),
        ("kid number", "Bearer " + _token(header=hdr(kid=5), payload=ok)),
        ("crit b64 with b64 true", "Bearer " + _token(header=hdr(crit=["b64"], b64=True), payload=ok)),
        ("crit b64 missing header", "Bearer " + _token(header=hdr(crit=["b64"]), payload=ok)),
        ("crit unknown", "Bearer " + _token(header=hdr(crit=["exp"]), payload=ok)),
        ("crit empty", "Bearer " + _token(header=hdr(crit=[]), payload=ok)),
        ("crit string", "Bearer " + _token(header=hdr(crit="b64"), payload=ok)),
        ("crit number inside", "Bearer " + _token(header=hdr(crit=[5]), payload=ok)),
        ("b64 false", "Bearer " + _token(header=hdr(b64=False), payload=ok)),
        ("b64 false with crit", "Bearer " + _token(header=hdr(b64=False, crit=["b64"]), payload=ok)),
        ("b64 false empty payload", "Bearer " + (lambda si: si + "." + _sign(si))(
            _b64(json.dumps(hdr(b64=False, crit=["b64"])).encode()) + ".")),
        ("header is a list", "Bearer " + _token(header="[]", payload=ok)),
        ("header not json", "Bearer " + _token(header="{alg", payload=ok)),
        ("payload is a list", "Bearer " + _token(payload="[1]")),
        ("payload not json", "Bearer " + _token(payload="{sub")),
        ("payload empty", "Bearer " + _token(payload="")),
        ("payload trailing garbage", "Bearer " + _token(payload=json.dumps(ok) + " x")),
        ("payload not utf-8", "Bearer " + _token(payload=b'{"sub":"7\xff","iat":1}')),
        ("padded header and payload", "Bearer " + (lambda si: si + "." + _sign(si))(
            base64.urlsafe_b64encode(b'{"alg":"HS256"}').decode() + "." + base64.urlsafe_b64encode(json.dumps(ok).encode()).decode())),
        ("exp is now", "Bearer " + _token(payload=claims(exp=now, iat=now - 100))),
        ("exp one second later", "Bearer " + _token(payload=claims(exp=now + 1, iat=now - 100))),
        ("exp float just after", "Bearer " + _token(payload=claims(exp=now + 0.75, iat=now - 100))),
        ("exp float just before", "Bearer " + _token(payload=claims(exp=now + 0.25, iat=now - 100))),
        ("lifetime 86400", "Bearer " + _token(payload=claims(iat=now - 100, exp=now - 100 + 86400))),
        ("lifetime 86401", "Bearer " + _token(payload=claims(iat=now - 100, exp=now - 100 + 86401))),
        ("lifetime float 86400.5", "Bearer " + _token(payload=claims(iat=now - 100, exp=now - 100 + 86400.5))),
        ("exp before iat", "Bearer " + _token(payload=claims(iat=now + 30, exp=now + 20))),
        ("iat leeway edge", "Bearer " + _token(payload=claims(iat=now + 60, exp=now + 100))),
        ("iat past leeway", "Bearer " + _token(payload=claims(iat=now + 61, exp=now + 100))),
        ("iat float", "Bearer " + _token(payload=claims(iat=float(iat)))),
        ("iat bool", "Bearer " + _token(payload=claims(iat=True))),
        ("iat string", "Bearer " + _token(payload=claims(iat=str(iat)))),
        ("iat null", "Bearer " + _token(payload=claims(iat=None))),
        ("iat missing", "Bearer " + _token(payload=claims(iat=...))),
        ("iat huge", "Bearer " + _token(payload=claims(iat=10**30, exp=10**30 + 5))),
        ("iat negative huge", "Bearer " + _token(payload=claims(iat=-(10**30)))),
        ("exp missing", "Bearer " + _token(payload=claims(exp=...))),
        ("exp null", "Bearer " + _token(payload=claims(exp=None))),
        ("exp string", "Bearer " + _token(payload=claims(exp=str(iat + 86400)))),
        ("exp true", "Bearer " + _token(payload=claims(exp=True))),
        ("exp false", "Bearer " + _token(payload=claims(exp=False))),
        ("exp huge", "Bearer " + _token(payload=claims(exp=10**30))),
        ("exp NaN", "Bearer " + _token(payload=json.dumps(claims()).replace(str(iat + 86400), "NaN"))),
        ("exp Infinity", "Bearer " + _token(payload=json.dumps(claims()).replace(str(iat + 86400), "Infinity"))),
        ("exp -Infinity", "Bearer " + _token(payload=json.dumps(claims()).replace(str(iat + 86400), "-Infinity"))),
        ("exp 1e400", "Bearer " + _token(payload=json.dumps(claims()).replace(str(iat + 86400), "1e400"))),
        ("exp exponent form", "Bearer " + _token(payload=json.dumps(claims()).replace(str(iat + 86400), "2.20907519e9"))),
        ("sub integer", "Bearer " + _token(payload=claims(sub=7))),
        ("sub empty", "Bearer " + _token(payload=claims(sub=""))),
        ("sub null", "Bearer " + _token(payload=claims(sub=None))),
        ("sub missing", "Bearer " + _token(payload=claims(sub=...))),
        ("sub leading zero", "Bearer " + _token(payload=claims(sub="007"))),
        ("sub zero", "Bearer " + _token(payload=claims(sub="0"))),
        ("sub max id", "Bearer " + _token(payload=claims(sub="9223372036854775807"))),
        ("sub above max id", "Bearer " + _token(payload=claims(sub="9223372036854775808"))),
        ("sub negative", "Bearer " + _token(payload=claims(sub="-1"))),
        ("sub with space", "Bearer " + _token(payload=claims(sub=" 7"))),
        ("sub arabic digit", "Bearer " + _token(payload=claims(sub="٧"))),
        ("sub list", "Bearer " + _token(payload=claims(sub=["7"]))),
        ("aud string", "Bearer " + _token(payload=claims(aud="x"))),
        ("aud empty string", "Bearer " + _token(payload=claims(aud=""))),
        ("aud empty list", "Bearer " + _token(payload=claims(aud=[]))),
        ("aud list", "Bearer " + _token(payload=claims(aud=["x"]))),
        ("aud zero", "Bearer " + _token(payload=claims(aud=0))),
        ("aud zero float", "Bearer " + _token(payload=claims(aud=0.0))),
        ("aud false", "Bearer " + _token(payload=claims(aud=False))),
        ("aud true", "Bearer " + _token(payload=claims(aud=True))),
        ("aud null", "Bearer " + _token(payload=claims(aud=None))),
        ("aud empty object", "Bearer " + _token(payload=claims(aud={}))),
        # PyJWT checks nbf against the wall clock, not TOKEN_NOW: "past" values are past for both, "future" for both.
        ("nbf past", "Bearer " + _token(payload=claims(nbf=1000))),
        ("nbf future", "Bearer " + _token(payload=claims(nbf=now + 1))),
        ("nbf float past", "Bearer " + _token(payload=claims(nbf=1000.9))),
        ("nbf string past", "Bearer " + _token(payload=claims(nbf="1000"))),
        ("nbf string with spaces", "Bearer " + _token(payload=claims(nbf=" 1000 "))),
        ("nbf string with underscore", "Bearer " + _token(payload=claims(nbf="1_000"))),
        ("nbf string bad underscore", "Bearer " + _token(payload=claims(nbf="1__000"))),
        ("nbf string future", "Bearer " + _token(payload=claims(nbf=str(now + 5)))),
        ("nbf string signed", "Bearer " + _token(payload=claims(nbf="+5"))),
        ("nbf string float", "Bearer " + _token(payload=claims(nbf="5.0"))),
        ("nbf string word", "Bearer " + _token(payload=claims(nbf="abc"))),
        ("nbf string empty", "Bearer " + _token(payload=claims(nbf=""))),
        ("nbf null", "Bearer " + _token(payload=claims(nbf=None))),
        ("nbf true", "Bearer " + _token(payload=claims(nbf=True))),
        ("nbf list", "Bearer " + _token(payload=claims(nbf=[]))),
        ("nbf NaN", "Bearer " + _token(payload=json.dumps(claims(nbf=12345)).replace("12345", "NaN"))),
        ("nbf Infinity", "Bearer " + _token(payload=json.dumps(claims(nbf=12345)).replace("12345", "Infinity"))),
        ("jti string", "Bearer " + _token(payload=claims(jti="j1"))),
        ("jti number", "Bearer " + _token(payload=claims(jti=5))),
        ("jti null", "Bearer " + _token(payload=claims(jti=None))),
        ("iss any", "Bearer " + _token(payload=claims(iss=5))),
        ("extra claims", "Bearer " + _token(payload=claims(role="admin", nested={"a": [1, 2]}))),
        ("duplicate sub last wins", "Bearer " + _token(payload=json.dumps(ok)[:-1] + ',"sub":"9"}')),
        ("payload with spaces", "Bearer " + _token(payload=json.dumps(ok, indent=2))),
        ("unicode escapes", "Bearer " + _token(payload=json.dumps(ok).replace('"sub"', '"\\u0073ub"'))),
    ]
    out = []
    for name, header in cases:
        sub = verify_token(bearer(header), TOKEN_SECRET, TOKEN_NOW) if header else None
        out.append({"name": name, "authorization": header, "sub": sub})
    return out


# Upstream behaviours: what the fake replica does with a /graphql call.
_UP_OK = {"mode": "ok", "status": 207, "contentType": "application/graphql-response+json", "body": '{"data":{"from":"replica"}}'}


def _gateway_cases() -> list:
    """(name, upstream, method, path, headers [[name, value]], body). Header values are Latin-1 text, as on the wire."""
    j = [["content-type", "application/json"]]
    q = '{"query":"{ __typename }"}'
    return [
        ("healthz", _UP_OK, "GET", "/healthz", [], None),
        ("forward", _UP_OK, "POST", "/graphql", j, q),
        ("forward with query string", _UP_OK, "POST", "/graphql?x=1&y=a%20b", j, q),
        ("forward percent-encoded path", _UP_OK, "POST", "/%67raphql", j, q),
        ("forward no body", _UP_OK, "POST", "/graphql", [], None),
        ("forward no content type", _UP_OK, "POST", "/graphql", [], q),
        ("GET graphql", _UP_OK, "GET", "/graphql", [], None),
        ("PUT graphql", _UP_OK, "PUT", "/graphql", j, q),
        ("DELETE graphql", _UP_OK, "DELETE", "/graphql", [], None),
        ("PATCH graphql", _UP_OK, "PATCH", "/graphql", j, q),
        ("OPTIONS graphql", _UP_OK, "OPTIONS", "/graphql", [], None),
        ("TRACE graphql", _UP_OK, "TRACE", "/graphql", [], None),
        ("FOO graphql", _UP_OK, "FOO", "/graphql", [], None),
        ("HEAD graphql", _UP_OK, "HEAD", "/graphql", [], None),
        ("HEAD healthz", _UP_OK, "HEAD", "/healthz", [], None),
        ("POST healthz", _UP_OK, "POST", "/healthz", j, q),
        ("trailing slash", _UP_OK, "POST", "/graphql/", j, q),
        ("upper case path", _UP_OK, "POST", "/GRAPHQL", j, q),
        ("deeper path", _UP_OK, "POST", "/graphql/extra", j, q),
        ("root", _UP_OK, "GET", "/", [], None),
        ("docs", _UP_OK, "GET", "/docs", [], None),
        ("openapi", _UP_OK, "GET", "/openapi.json", [], None),
        ("healthz trailing slash", _UP_OK, "GET", "/healthz/", [], None),
        ("unknown with query", _UP_OK, "GET", "/nope?a=1", [], None),
        ("body of 100 KB", _UP_OK, "POST", "/graphql", j, {"repeat": "x", "count": 100 * 1024}),
        ("body of 100 KB + 1", _UP_OK, "POST", "/graphql", j, {"repeat": "x", "count": 100 * 1024 + 1}),
        ("body of 1 MB", _UP_OK, "POST", "/graphql", j, {"repeat": "x", "count": 1024 * 1024}),
        ("only listed headers", _UP_OK, "POST", "/graphql",
         j + [["accept", "application/json"], ["cookie", "s=1"], ["x-forwarded-for", "1.2.3.4"], ["x-real-ip", "1.2.3.4"],
              ["forwarded", "for=1.2.3.4"], ["x-forwarded-host", "evil"], ["user-agent", "ua"], ["origin", "http://evil"]], q),
        ("request id kept", _UP_OK, "POST", "/graphql", j + [["x-request-id", "abc-123"]], q),
        ("request id empty", _UP_OK, "POST", "/graphql", j + [["x-request-id", ""]], q),
        ("request id non-ascii", _UP_OK, "POST", "/graphql", j + [["x-request-id", "caf\xe9"]], q),
        ("accept non-ascii", _UP_OK, "POST", "/graphql", j + [["accept", "caf\xe9/json"]], q),
        ("content type non-ascii", _UP_OK, "POST", "/graphql", [["content-type", "application/json\xe9"]], q),
        ("accept empty", _UP_OK, "POST", "/graphql", j + [["accept", ""]], q),
        ("content type with charset", _UP_OK, "POST", "/graphql", [["content-type", "application/json; charset=utf-8"]], q),
        ("bad token dropped", _UP_OK, "POST", "/graphql", j + [["authorization", "Bearer garbage"]], q),
        ("basic auth dropped", _UP_OK, "POST", "/graphql", j + [["authorization", "Basic dXNlcjpwYXNz"]], q),
        ("non-ascii token dropped", _UP_OK, "POST", "/graphql", j + [["authorization", "Bearer caf\xe9"]], q),
        ("upstream 500 text", {"mode": "ok", "status": 500, "contentType": "text/plain", "body": "boom"}, "POST", "/graphql", j, q),
        ("upstream 200 no content type", {"mode": "ok", "status": 200, "contentType": None, "body": "raw"}, "POST", "/graphql", j, q),
        ("upstream 400 json", {"mode": "ok", "status": 400, "contentType": "application/json",
                               "body": '{"errors":[{"message":"bad"}]}'}, "POST", "/graphql", j, q),
        ("upstream 204 empty", {"mode": "ok", "status": 204, "contentType": None, "body": ""}, "POST", "/graphql", j, q),
        ("upstream non-ascii body", {"mode": "ok", "status": 200, "contentType": "application/json",
                                     "body": '{"data":{"name":"Zoë 日本 \U0001F697"}}'}, "POST", "/graphql", j, q),
        ("upstream down", {"mode": "down"}, "POST", "/graphql", j, q),
        ("upstream drops the connection", {"mode": "drop"}, "POST", "/graphql", j, q),
        ("upstream too slow", {"mode": "slow"}, "POST", "/graphql", j, q),
        ("upstream down, healthz still ok", {"mode": "down"}, "GET", "/healthz", [], None),
        ("upstream down, unknown route", {"mode": "down"}, "GET", "/graphql", [], None),
        ("oversized and upstream down", {"mode": "down"}, "POST", "/graphql", j, {"repeat": "x", "count": 100 * 1024 + 1}),
    ]


def gateway_http_vectors() -> list:
    from api_gateway.balancing import NaiveRoundRobinBalancer
    from api_gateway.main import Edge, create_app as create_edge
    from api_gateway.policy import DEFAULT_POLICY_FILE, InMemoryPolicyStore
    from api_gateway.routing import NaivePrefixRouter
    from sequoia_common.ratelimit import InProcessCounterStore, load_policy_file

    replica = "http://replica-a"
    out = []
    for name, upstream, method, path, headers, body in _gateway_cases():
        seen = []

        def fake(request: httpx.Request, upstream=upstream, seen=seen) -> httpx.Response:
            if request.url.path == "/healthz":
                return httpx.Response(200, json={"status": "ok"})
            if upstream["mode"] == "down":
                raise httpx.ConnectError("connection refused", request=request)
            seen.append(request)
            if upstream["mode"] == "drop":
                raise httpx.RemoteProtocolError("server disconnected without sending a response")
            if upstream["mode"] == "slow":
                raise httpx.ReadTimeout("no answer")
            h = {"content-type": upstream["contentType"]} if upstream["contentType"] else {}
            return httpx.Response(upstream["status"], content=upstream["body"].encode(), headers={**h, "x-secret": "no"})

        client = httpx.AsyncClient(transport=httpx.MockTransport(fake))
        edge = Edge(NaivePrefixRouter(), NaiveRoundRobinBalancer([replica], client), client, TOKEN_SECRET,
                    InProcessCounterStore(lambda: 0), InMemoryPolicyStore(load_policy_file(DEFAULT_POLICY_FILE)))
        tc = TestClient(create_edge(edge), follow_redirects=False, raise_server_exceptions=True)
        tc.headers.clear()
        data = None if body is None else (body["repeat"] * body["count"] if isinstance(body, dict) else body).encode()
        r = tc.request(method, path, headers=[(k.encode("latin-1"), v.encode("latin-1")) for k, v in headers], content=data)
        item = {"name": name, "upstream": upstream, "method": method, "path": path, "headers": headers, "body": body,
                "status": r.status_code, "contentType": r.headers.get("content-type"),
                "xUpstream": r.headers.get("x-upstream") is not None, "response": r.content.decode("utf-8"),
                "forwarded": len(seen)}
        if seen:
            sent = seen[-1]
            rid = sent.headers.get("x-request-id")
            given = next((v for k, v in headers if k == "x-request-id"), None)
            item["sent"] = {
                "method": sent.method, "target": sent.url.raw_path.decode("ascii"),
                "contentType": sent.headers.get("content-type"), "accept": sent.headers.get("accept"),
                "authorization": sent.headers.get("authorization"),
                "requestId": "kept" if rid == given else ("new" if rid and len(rid) == 32 and all(
                    c in "0123456789abcdef" for c in rid) else rid),
                "bodyLength": len(sent.content), "bodySame": sent.content == (data or b""),
            }
        out.append(item)
    return out


GATEWAY_OUT = ROOT / "1java/api-gateway/src/test/resources/vectors"


def ratelimit_vectors() -> dict:
    """Step 4 of api-gateway: (sub or None, peer, now_ms) requests through 2python's refuse_if_limited with the packaged
    policies (scaled down) on an InProcessCounterStore; each answer is null (forwarded) or [status, retry-after, body]."""
    from types import SimpleNamespace
    from api_gateway.policy import InMemoryPolicyStore
    from api_gateway.ratelimit import refuse_if_limited
    from sequoia_common.ratelimit import InProcessCounterStore, Policy

    policies = {"anonymous": Policy("anonymous", 6, 60, 3), "user": Policy("user", 4, 10, 2)}

    async def run(steps):
        now = [0]
        store, provider = InProcessCounterStore(lambda: now[0]), InMemoryPolicyStore(policies)
        out = []
        for sub, peer, t in steps:
            now[0] = t
            r = await refuse_if_limited(store, provider, sub, SimpleNamespace(client=SimpleNamespace(host=peer)))
            out.append([sub, peer, t, None if r is None else [r.status_code, r.headers["retry-after"], r.body.decode()]])
        return out

    scenarios = [
        ("anonymous burst", [(None, "10.0.0.1", t) for t in (0, 100, 200, 300, 999, 1000, 1001, 1200, 1500)]),
        ("anonymous sustained", [(None, "10.0.0.1", t) for t in range(0, 12000, 700)] + [(None, "10.0.0.1", 60000),
                                                                                       (None, "10.0.0.1", 61000)]),
        ("peers counted apart", [(None, p, 0) for p in ("10.0.0.1", "10.0.0.2", "10.0.0.1", "10.0.0.2", "10.0.0.1",
                                                          "10.0.0.1", "10.0.0.2", "10.0.0.2")]),
        ("users counted apart from their peer", [("1", "10.0.0.1", 0), ("1", "10.0.0.1", 1), ("1", "10.0.0.1", 2),
                                                 (None, "10.0.0.1", 3), ("2", "10.0.0.1", 4), ("2", "10.0.0.1", 5),
                                                 ("2", "10.0.0.1", 6), ("1", "10.0.0.1", 1001), ("1", "10.0.0.1", 2002),
                                                 ("1", "10.0.0.1", 3003), ("1", "10.0.0.1", 9999), ("1", "10.0.0.1", 10000)]),
        ("retry-after rounds up", [("7", "p", 0), ("7", "p", 1), ("7", "p", 2), ("7", "p", 1000), ("7", "p", 1001),
                                   ("7", "p", 1002), ("7", "p", 2500), ("7", "p", 9001)]),
    ]
    rnd = random.Random(4)
    steps, t = [], 0
    for _ in range(400):
        t += rnd.choice([0, 1, 50, 200, 700, 3000])
        steps.append((rnd.choice([None, None, "1", "2"]), rnd.choice(["10.0.0.1", "10.0.0.2"]), t))
    scenarios.append(("random", steps))
    return {"policies": {n: [p.sustained_limit, p.window_seconds, p.burst_limit] for n, p in policies.items()},
            "scenarios": [{"name": n, "steps": asyncio.run(run(s))} for n, s in scenarios]}


def late_fee_vectors() -> list:
    """Seconds late around every border of the rule, at rates that divide by 6 and rates that do not."""
    due = datetime(2030, 6, 4, 10, tzinfo=timezone.utc)
    borders = [0, 29 * 60, 30 * 60, *(h * 3600 for h in range(1, 8)), *(86400 * n + x for n in (1, 2, 30) for x in (0, 1740, 3600, 10800, 18000, 21600))]
    late = sorted({-86400, *(b + x for b in borders for x in (-1, 0, 1))})
    return [{"returnAt": format_datetime(due), "returnedAt": format_datetime(due + timedelta(seconds=s)), "dailyRateCents": rate,
             "lateFeeCents": late_fee_cents(due, due + timedelta(seconds=s), rate)} for rate in (6000, 5000, 4999, 1, 1_000_000) for s in late]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    BOOKING_OUT.mkdir(parents=True, exist_ok=True)
    CACHE_OUT.mkdir(parents=True, exist_ok=True)
    GATEWAY_OUT.mkdir(parents=True, exist_ok=True)
    for directory, name, data in ((OUT, "datetime", datetime_vectors()), (OUT, "ids", id_vectors()),
                                  (BOOKING_OUT, "quote", quote_vectors()), (BOOKING_OUT, "transitions", transition_vectors()),
                                  (BOOKING_OUT, "late_fee", late_fee_vectors()),
                                  (CACHE_OUT, "counters", counter_vectors()), (CACHE_OUT, "http", http_vectors()),
                                  (GATEWAY_OUT, "tokens", token_vectors()), (GATEWAY_OUT, "http", gateway_http_vectors()),
                                  (GATEWAY_OUT, "ratelimit", ratelimit_vectors())):
        path = directory / f"{name}.json"
        text = "[\n" + ",\n".join(json.dumps(x, separators=(",", ":")) for x in data) + "\n]\n" if name == "counters" \
            else json.dumps(data, indent=1) + "\n"
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
