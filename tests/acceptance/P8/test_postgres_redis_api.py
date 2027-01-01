"""P8-F1 exit criteria: the same stack on Postgres and Redis (docs/proposals/P8 Plan.md, section 3 "P8-F1" and section 4;
docs/Tasks.md section 13.1). No contract changes.

These tests are about the databases, so they run only when the stack under test keeps its data in Postgres and counts
requests in Redis: `DB=postgres python scripts/verify.py phase P8` (or a later phase). That run also runs the tests of
P0 to P7 and P9 on unchanged: "the same behaviour" is their job, not this file's.

What this file reads from the environment, set by that run (Tasks 13.1):
- `FLEET_DB_URL`, `BOOKING_DB_URL`, `USER_DB_URL`, `PAYMENT_DB_URL`: in the stack's own form; the database name is the path.
- `PG_URL`: `postgresql://user:password@host:port/database`, a role that may read and write the four databases.
- `REDIS_URL`: the Redis database the rate limiter counts in; nothing else writes keys there.

The tests that write rows themselves do it in a transaction they roll back, in the year 2090: `free_start` of the
other tests draws from 2035 to 2085.
"""
import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from urllib.parse import urlsplit, urlunsplit

import pytest
from conftest import BOOKING, EDGE, FLEET, Gql, free_start

DAY = timedelta(days=1)
DATABASES = {"USER_DB_URL": "users", "FLEET_DB_URL": "vehicle_holds", "BOOKING_DB_URL": "reservations",
             "PAYMENT_DB_URL": "ledger_entries"}

CREATE = ("mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) "
          "{ id confirmationCode status } }")
CANCEL = "mutation($c: String!) { cancelReservation(confirmationCode: $c) { status } }"


def dsn(variable: str) -> str:
    """The database of one service, as the role of PG_URL."""
    url = os.environ.get(variable, "")
    scheme = url.removeprefix("jdbc:").partition(":")[0]
    assert scheme.startswith("postgres"), (f"{variable} is {scheme or 'not set'}, not Postgres: "
                                           "run `DB=postgres python scripts/verify.py phase P8`")
    assert os.environ.get("PG_URL"), "PG_URL is not set: run `DB=postgres python scripts/verify.py phase P8`"
    name = urlsplit(url.removeprefix("jdbc:")).path.lstrip("/")
    assert name, f"{variable} names no database"
    return urlunsplit(urlsplit(os.environ["PG_URL"])._replace(path="/" + name))


def rows(variable: str, query: str, *args) -> list[dict]:
    import asyncpg

    async def ask() -> list[dict]:
        db = await asyncpg.connect(dsn(variable), timeout=10)
        try:
            return [dict(r) for r in await db.fetch(query, *args)]
        finally:
            await db.close()

    return asyncio.run(ask())


def z(t) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def text(t) -> str:
    """As the time columns hold it: UTC without a zone."""
    return t.strftime("%Y-%m-%d %H:%M:%S")


@pytest.fixture(scope="module")
def vehicle() -> str:
    return Gql(FLEET)("{ vehicles { id } }")["vehicles"][0]["id"]


@pytest.mark.parametrize("variable", list(DATABASES))
def test_every_service_keeps_its_tables_in_postgres_made_by_the_migrations(variable):
    tables = {r["table_name"] for r in rows(variable, "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")}
    assert DATABASES[variable] in tables, tables
    assert "flyway_schema_history" in tables, f"{variable}: the tables were not made by Flyway ({tables})"
    assert rows(variable, "SELECT count(*) AS n FROM flyway_schema_history WHERE success")[0]["n"] >= 1


def test_each_service_has_its_own_database():
    names = [urlsplit(dsn(v)).path for v in DATABASES]
    assert len(set(names)) == len(names), names
    fleet_tables = {r["table_name"] for r in rows("FLEET_DB_URL", "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")}
    assert not fleet_tables & {"users", "reservations", "ledger_entries"}, fleet_tables


def test_time_columns_are_utc_without_a_zone_as_in_sqlite():
    """Both stacks and the helpers of the probes write and read the same text: 'YYYY-MM-DD HH:MM:SS[.ffffff]' in UTC."""
    kinds = {(r["column_name"], r["data_type"]) for r in rows(
        "FLEET_DB_URL", "SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'vehicle_holds'")}
    assert {("start_at", "timestamp without time zone"), ("end_at", "timestamp without time zone")} <= kinds, kinds
    kinds = {(r["column_name"], r["data_type"]) for r in rows(
        "BOOKING_DB_URL", "SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'reservations'")}
    assert {("pickup_at", "timestamp without time zone"), ("return_at", "timestamp without time zone")} <= kinds, kinds


def test_a_booking_and_its_hold_are_rows_in_postgres(booking, vehicle):
    start = free_start(3)
    r = booking(CREATE, {"v": vehicle, "p": z(start), "r": z(start + 3 * DAY)})["createReservation"]
    assert r["status"] == "CONFIRMED"
    stored = rows("BOOKING_DB_URL", "SELECT status FROM reservations WHERE confirmation_code = $1", r["confirmationCode"])
    assert [s["status"] for s in stored] == ["CONFIRMED"]
    holds = rows("FLEET_DB_URL", "SELECT vehicle_id, kind, order_id, start_at, end_at FROM vehicle_holds WHERE reservation_id = $1", r["id"])
    assert len(holds) == 1, holds
    assert (str(holds[0]["vehicle_id"]), holds[0]["kind"], holds[0]["order_id"]) == (vehicle, "RESERVATION", r["id"])
    assert (text(holds[0]["start_at"]), text(holds[0]["end_at"])) == (text(start), text(start + 3 * DAY))
    assert booking(CANCEL, {"c": r["confirmationCode"]})["cancelReservation"]["status"] == "CANCELLED"
    assert rows("FLEET_DB_URL", "SELECT 1 FROM vehicle_holds WHERE order_id = $1", r["id"]) == []


def test_twenty_at_once_leave_one_hold_in_postgres(booking, vehicle):
    start = free_start(2)
    ask = {"v": vehicle, "p": z(start), "r": z(start + 2 * DAY)}
    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(lambda _: booking.raw(CREATE, ask), range(20)))
    won = [r["data"]["createReservation"] for r in results if not r.get("errors")]
    lost = [r["errors"][0]["extensions"]["code"] for r in results if r.get("errors")]
    assert len(won) == 1, f"{len(won)} of 20 concurrent bookings succeeded"
    assert lost == ["VEHICLE_UNAVAILABLE"] * 19
    holds = rows("FLEET_DB_URL", "SELECT reservation_id FROM vehicle_holds WHERE vehicle_id = $1 AND start_at < $2::text::timestamp AND end_at > $3::text::timestamp",
                 int(vehicle), text(start + 2 * DAY), text(start))
    assert [h["reservation_id"] for h in holds] == [won[0]["id"]]
    stored = rows("BOOKING_DB_URL", "SELECT count(*) AS n FROM reservations WHERE vehicle_id = $1 AND pickup_at = $2::text::timestamp AND status = 'CONFIRMED'",
                  vehicle, text(start))  # booking keeps fleet's id as text
    assert stored[0]["n"] == 1


INSERT = ("INSERT INTO vehicle_holds (vehicle_id, start_at, end_at, reservation_id, kind) "
          "VALUES ($1, $2::text::timestamp, $3::text::timestamp, $4, 'RESERVATION')")


def _in_a_transaction_rolled_back(steps) -> None:
    """`steps(db, insert, refused)`; nothing it writes stays."""
    import asyncpg

    async def run() -> None:
        db = await asyncpg.connect(dsn("FLEET_DB_URL"), timeout=10)
        tx = db.transaction()
        await tx.start()
        try:
            vehicle_id = await db.fetchval("SELECT min(id) FROM vehicles")

            async def insert(key: str, start: str, end: str) -> None:
                await db.execute(INSERT, vehicle_id, start, end, key)

            async def refused(key: str, start: str, end: str) -> None:
                point = db.transaction()  # a savepoint: the refused row must not end the test's transaction
                await point.start()
                try:
                    await insert(key, start, end)
                except asyncpg.exceptions.ExclusionViolationError:
                    await point.rollback()
                    return
                await point.rollback()
                raise AssertionError(f"the database took the hold {key} [{start}, {end}), which overlaps another order's")

            await steps(db, insert, refused)
        finally:
            await tx.rollback()
            await db.close()

    asyncio.run(run())


def test_the_database_itself_refuses_an_overlapping_hold_of_another_order():
    """The exclusion constraint of Plan section 4: it holds whatever the services check first, and with several replicas."""
    async def steps(db, insert, refused):
        await insert("p8-a", "2090-03-10 10:00:00", "2090-03-13 10:00:00")
        await refused("p8-b", "2090-03-10 10:00:00", "2090-03-13 10:00:00")  # the same window
        await refused("p8-b", "2090-03-12 10:00:00", "2090-03-20 10:00:00")  # over its end
        await refused("p8-b", "2090-03-01 10:00:00", "2090-03-10 10:00:01")  # over its start, by a second
        await refused("p8-b", "2090-03-11 10:00:00", "2090-03-12 10:00:00")  # inside it
        await refused("p8-b", "2090-03-01 10:00:00", "2090-04-01 10:00:00")  # around it
        await insert("p8-b", "2090-03-13 10:00:00", "2090-03-15 10:00:00")  # back to back: half-open, no overlap
        await insert("p8-c", "2090-03-08 10:00:00", "2090-03-10 10:00:00")

    _in_a_transaction_rolled_back(steps)


def test_two_holds_of_one_order_may_overlap_for_the_moment_of_a_change():
    """fleet.proto, "Holds (P6)": the hold that replaces another has the key "<reservation id>#<random>"; the order is the key
    up to the first "#". The risk P6 left for P8: the old and the new hold of one reservation must not collide."""
    async def steps(db, insert, refused):
        await insert("p8-a", "2090-05-10 10:00:00", "2090-05-13 10:00:00")
        await insert("p8-a#1f0e", "2090-05-11 10:00:00", "2090-05-15 10:00:00")
        await insert("p8-a#77aa", "2090-05-09 10:00:00", "2090-05-12 10:00:00")  # a second attempt: the services refuse it, the constraint does not
        assert [r["order_id"] for r in await db.fetch("SELECT order_id FROM vehicle_holds WHERE reservation_id LIKE 'p8-a%'")] == ["p8-a"] * 3
        await refused("p8-b", "2090-05-14 10:00:00", "2090-05-16 10:00:00")  # the new hold of p8-a is a hold like any other
        await refused("p8-ab", "2090-05-10 10:00:00", "2090-05-11 10:00:00")  # another order whose key only begins the same way

    _in_a_transaction_rolled_back(steps)


def test_a_one_way_hold_has_no_end_for_the_database_until_the_vehicle_has_moved():
    """fleet.proto, "One-way holds (P7)": a hold with a drop-off location counts as if it had no end_at."""
    async def steps(db, insert, refused):
        elsewhere = await db.fetchval("SELECT max(id) FROM locations")
        await insert("p8-a", "2090-07-10 10:00:00", "2090-07-13 10:00:00")
        await db.execute("UPDATE vehicle_holds SET dropoff_location_id = $1 WHERE reservation_id = 'p8-a'", elsewhere)
        await refused("p8-b", "2090-07-13 10:00:00", "2090-07-15 10:00:00")  # right after its end
        await refused("p8-b", "2091-01-01 10:00:00", "2091-01-02 10:00:00")  # and months later
        await insert("p8-c", "2090-07-01 10:00:00", "2090-07-10 10:00:00")  # before it starts: free
        await db.execute("UPDATE vehicle_holds SET dropoff_location_id = NULL WHERE reservation_id = 'p8-a'")  # MoveVehicle
        await insert("p8-b", "2090-07-13 10:00:00", "2090-07-15 10:00:00")
        point = db.transaction()
        await point.start()
        try:  # and a hold that is in the way cannot become one-way
            await db.execute("UPDATE vehicle_holds SET dropoff_location_id = $1 WHERE reservation_id = 'p8-a'", elsewhere)
            raise AssertionError("p8-a became a hold without an end although p8-b comes after it")
        except __import__("asyncpg").exceptions.ExclusionViolationError:
            await point.rollback()

    _in_a_transaction_rolled_back(steps)


def test_the_rate_limiter_counts_in_redis_and_every_key_expires():
    """Plan F1: RedisCounterStore. A key without an expiry would stay for ever: one per client that ever called."""
    import redis

    assert os.environ.get("REDIS_URL"), "REDIS_URL is not set: run `DB=postgres python scripts/verify.py phase P8`"
    db = redis.Redis.from_url(os.environ["REDIS_URL"], socket_timeout=10)
    assert "data" in Gql(EDGE).raw("{ __typename }")
    keys = db.keys("*")
    assert keys, "a request went through api-gateway, but Redis holds no key"
    for key in keys:
        assert db.ttl(key) != -1, f"the key {key!r} never expires"  # -2: it expired just now
