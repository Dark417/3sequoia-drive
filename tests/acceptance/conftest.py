"""Black-box helpers shared by every acceptance test.

Tests know URLs only. STACK=python (default) targets the 908x block, STACK=java the 808x block,
so the same files check both backends.
"""
import os
import pathlib
import random
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone

import httpx
import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
HTTP_BASE = {"python": 9080, "java": 8080}[os.environ.get("STACK", "python")]
GATEWAY = f"http://localhost:{HTTP_BASE + 1}"
USER = f"http://localhost:{HTTP_BASE + 2}"
FLEET = f"http://localhost:{HTTP_BASE + 3}"
BOOKING = f"http://localhost:{HTTP_BASE + 4}"


class Gql:
    def __init__(self, base: str, token: str | None = None):
        self.base = base
        self.token = token

    def as_user(self, token: str | None) -> "Gql":
        """The same endpoint, called as the owner of this token (None: nobody signed in)."""
        return Gql(self.base, token)

    def raw(self, query: str, variables: dict | None = None) -> dict:
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        r = httpx.post(f"{self.base}/graphql", json={"query": query, "variables": variables or {}}, headers=headers, timeout=10)
        assert r.headers["content-type"].startswith("application/"), r.text
        return r.json()

    def error_code(self, query: str, variables: dict | None = None) -> str | None:
        """The extensions.code of the first error; fails when the request succeeded."""
        body = self.raw(query, variables)
        assert body.get("errors"), f"expected an error, got {body}"
        return (body["errors"][0].get("extensions") or {}).get("code")

    def __call__(self, query: str, variables: dict | None = None) -> dict:
        body = self.raw(query, variables)
        assert "errors" not in body, body["errors"]
        return body["data"]


PASSWORD = "correct horse battery"
REGISTER = "mutation($e: String!, $p: String!) { register(email: $e, password: $p) { token user { id email } } }"


def new_customer(password: str = PASSWORD) -> dict:
    """Registers a fresh account on the user subgraph: {"token", "user": {"id", "email"}, "password"}."""
    email = f"t-{uuid.uuid4().hex[:16]}@example.com"
    return {**Gql(USER)(REGISTER, {"e": email, "p": password})["register"], "password": password}


@pytest.fixture(scope="session")
def customer() -> dict:
    """The account the `booking` and `gw` fixtures are signed in as (P2 on: booking needs a customer)."""
    return new_customer()


@pytest.fixture(scope="session")
def fleet() -> Gql:
    return Gql(FLEET)


@pytest.fixture(scope="session")
def booking(customer) -> Gql:
    return Gql(BOOKING, customer["token"])


@pytest.fixture(scope="session")
def gw(customer) -> Gql:
    """The supergraph: what ui-web talks to from P1 on. Signed in as `customer`."""
    return Gql(GATEWAY, customer["token"])


@pytest.fixture(scope="session")
def users() -> Gql:
    """The user subgraph, nobody signed in."""
    return Gql(USER)


@pytest.fixture(scope="session")
def anon_gw() -> Gql:
    """The supergraph with nobody signed in; use `.as_user(token)` to act as somebody."""
    return Gql(GATEWAY)


@pytest.fixture(scope="session")
def anon_booking() -> Gql:
    """The booking subgraph with nobody signed in."""
    return Gql(BOOKING)


def free_start(days: float) -> datetime:
    """A random whole hour between 2035 and 2085 from which no vehicle is held, from a day before until a day after `days`.
    Drawn again when an earlier test is in the way (user, 2026-12-15: card "P5 locked test flaky" = A)."""
    fleet = Gql(FLEET)
    everything = len(fleet("{ vehicles { id } }")["vehicles"])
    for _ in range(50):
        start = datetime(2035, 1, 1, tzinfo=timezone.utc) + timedelta(hours=random.randrange(50 * 365 * 24))
        around = {"p": (start - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"), "r": (start + timedelta(days=days + 1)).strftime("%Y-%m-%dT%H:%M:%SZ")}
        if len(fleet("query($p: DateTime, $r: DateTime) { vehicles(pickupAt: $p, returnAt: $r) { id } }", around)["vehicles"]) == everything:
            return start
    raise AssertionError("no free days found in 50 tries")


# --- P3: the edge. ui-web talks only to api-gateway; the fixtures above keep calling graphql-gateway directly. ---
EDGE = f"http://localhost:{HTTP_BASE}"
LOCAL_CACHE = f"http://localhost:{HTTP_BASE + 9}"


@pytest.fixture(scope="session")
def edge() -> Gql:
    """api-gateway with nobody signed in; use `.as_user(token)` to act as somebody."""
    return Gql(EDGE)


# --- P5: the counter. `verify.py phase P5` registers the account, then restarts user-service with SEED_STAFF_EMAIL. ---
LOGIN = "mutation($e: String!, $p: String!) { login(email: $e, password: $p) { token user { id email } } }"


@pytest.fixture(scope="session")
def staff() -> dict:
    """The seeded STAFF account, signed in: {"token", "user": {"id", "email"}}."""
    email = os.environ.get("SEED_STAFF_EMAIL")
    assert email, "SEED_STAFF_EMAIL is not set: run `python scripts/verify.py phase P5`"
    return Gql(USER)(LOGIN, {"e": email, "p": PASSWORD})["login"]


def _booking_db() -> str:
    url = os.environ.get("BOOKING_DB_URL")
    if url:
        return url.removeprefix("sqlite+aiosqlite:///").removeprefix("jdbc:sqlite:")
    return str(REPO / {"python": "2python", "java": "1java"}[os.environ.get("STACK", "python")] / ".data" / "booking.db")


def set_time(confirmation_code: str, column: str, ago: timedelta) -> None:
    """Moves one reservation's pickup_at or return_at to `ago` before now, in booking's own database.

    The only step that is not black box: no API can book in the past, and the late fee and the no-show rule are about
    the past (P9: so is a request that expired). Both stacks keep the same table and the same text format (compared by the unit tests of 1java).
    """
    assert column in ("pickup_at", "return_at", "expires_at", "returned_at")  # P9: expires_at, for a request the host does not answer; P10: returned_at (14 days)
    text = (datetime.now(timezone.utc) - ago).strftime("%Y-%m-%d %H:%M:%S.000000")
    with closing(sqlite3.connect(f"file:{_booking_db()}?mode=rw", uri=True, timeout=10)) as db, db:
        done = db.execute(f"UPDATE reservations SET {column} = ? WHERE confirmation_code = ?", (text, confirmation_code))
        assert done.rowcount == 1, f"no reservation {confirmation_code} in {_booking_db()}"


# --- P6: the fleet. `verify.py phase P6` also registers this account and restarts user-service with SEED_ADMIN_EMAIL. ---
@pytest.fixture(scope="session")
def admin() -> dict:
    """The seeded ADMIN account, signed in: {"token", "user": {"id", "email"}}."""
    email = os.environ.get("SEED_ADMIN_EMAIL")
    assert email, "SEED_ADMIN_EMAIL is not set: run `python scripts/verify.py phase P6`"
    return Gql(USER)(LOGIN, {"e": email, "p": PASSWORD})["login"]
