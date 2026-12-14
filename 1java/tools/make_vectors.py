"""Writes the test vectors the Java `common` tests check, from the Python reference functions.

Run from the repo root after changing an input list or the Python behaviour, then commit the JSON:
    python 1java/tools/make_vectors.py
Output: 1java/common/src/test/resources/vectors/{datetime,ids}.json and
        1java/booking-service/src/test/resources/vectors/{quote,transitions}.json
        1java/local-cache/src/test/resources/vectors/{counters,http}.json
"""
import asyncio
import base64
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
from fastapi.testclient import TestClient  # noqa: E402
from local_cache.main import create_app  # noqa: E402
from sequoia_common.ids import parse_id  # noqa: E402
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


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    BOOKING_OUT.mkdir(parents=True, exist_ok=True)
    CACHE_OUT.mkdir(parents=True, exist_ok=True)
    for directory, name, data in ((OUT, "datetime", datetime_vectors()), (OUT, "ids", id_vectors()),
                                  (BOOKING_OUT, "quote", quote_vectors()), (BOOKING_OUT, "transitions", transition_vectors()),
                                  (CACHE_OUT, "counters", counter_vectors()), (CACHE_OUT, "http", http_vectors())):
        path = directory / f"{name}.json"
        text = "[\n" + ",\n".join(json.dumps(x, separators=(",", ":")) for x in data) + "\n]\n" if name == "counters" \
            else json.dumps(data, indent=1) + "\n"
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
