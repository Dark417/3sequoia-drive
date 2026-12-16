"""P6-F0-T2: who may call the Admin operations, and a fleet database from before P6."""
import sqlite3
from datetime import datetime, timezone

import httpx
import pytest
from graphql import parse

from fleet_service.main import app
from fleet_service.schema import schema
from sequoia_common.auth import issue_token

SECRET = "f" * 32
OLD_TABLES = """
CREATE TABLE locations (id INTEGER NOT NULL, code VARCHAR NOT NULL, name VARCHAR NOT NULL, city VARCHAR NOT NULL, state VARCHAR NOT NULL, PRIMARY KEY (id), UNIQUE (code));
CREATE TABLE vehicles (id INTEGER NOT NULL, make VARCHAR NOT NULL, model VARCHAR NOT NULL, year INTEGER NOT NULL, vehicle_class VARCHAR NOT NULL,
  seats INTEGER NOT NULL, transmission VARCHAR NOT NULL, daily_rate_cents INTEGER NOT NULL, location_id INTEGER NOT NULL, PRIMARY KEY (id),
  FOREIGN KEY(location_id) REFERENCES locations (id));
CREATE TABLE vehicle_holds (id INTEGER NOT NULL, vehicle_id INTEGER NOT NULL, start_at DATETIME NOT NULL, end_at DATETIME NOT NULL,
  reservation_id VARCHAR NOT NULL, PRIMARY KEY (id), FOREIGN KEY(vehicle_id) REFERENCES vehicles (id), UNIQUE (reservation_id));
INSERT INTO locations VALUES (1, 'OLD', 'Old Branch', 'Waco', 'TX');
INSERT INTO vehicles VALUES (1, 'Ford', 'T', 2020, 'TRUCK', 2, 'MANUAL', 5000, 1);
INSERT INTO vehicle_holds VALUES (1, 1, '2040-01-01 00:00:00.000000', '2040-01-03 00:00:00.000000', 'r-old');
"""


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("FLEET_GRPC_PORT", "0")
    monkeypatch.setenv("FLEET_DB_URL", f"sqlite+aiosqlite:///{(tmp_path / 'fleet.db').as_posix()}")
    return tmp_path / "fleet.db"


async def ask(query: str, role: str | None = None) -> dict:
    headers = {"Authorization": f"Bearer {issue_token('7', SECRET, datetime.now(timezone.utc), role)}"} if role else {}
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
            return (await c.post("/graphql", json={"query": query}, headers=headers)).json()


def code(body: dict) -> str | None:
    return (body["errors"][0].get("extensions") or {}).get("code") if body.get("errors") else None


async def test_only_an_admin_passes(db):
    for role, expected in ((None, "UNAUTHENTICATED"), ("CUSTOMER", "FORBIDDEN"), ("STAFF", "FORBIDDEN"), ("ADMIN", None)):
        assert code(await ask('mutation { endMaintenance(id: "1") }', role)) == expected, role
        assert code(await ask("{ adminVehicles { id } }", role)) == expected, role
    assert code(await ask("{ vehicles { id } }")) is None


async def test_every_admin_operation_of_the_contract_has_the_check():
    """The operations marked "Admin only" in the schema, each called by nobody."""
    values = {"ID!": '"1"', "VehicleClass!": "SUV", "Int!": "5000", "DateTime!": '"2040-01-01T00:00:00Z"',
              "VehicleInput!": '{make: "a", model: "b", year: 2000, vehicleClass: SUV, seats: 4, transmission: MANUAL, dailyRateCents: 5000, locationId: "1"}',
              "LocationInput!": '{code: "AB", name: "a", city: "b", state: "TX"}'}
    seen = 0
    for kind in ("Query", "Mutation"):
        for name, field in schema._schema.type_map[kind].fields.items():
            if not (field.description or "").startswith("Admin only"):
                continue
            args = ", ".join(f"{a}: {values[str(arg.type)]}" for a, arg in field.args.items())
            leaf = "" if str(field.type) == "Boolean!" else " { __typename }"
            query = f"{kind.lower()} {{ {name}{f'({args})' if args else ''}{leaf} }}"
            parse(query)
            result = await schema.execute(query, context_value={"identity": None})
            assert [e.extensions["code"] for e in result.errors] == ["UNAUTHENTICATED"], name
            seen += 1
    assert seen == 13


async def test_a_database_from_before_p6_starts_and_keeps_its_rows(db):
    with sqlite3.connect(db) as c:
        c.executescript(OLD_TABLES)
    query = """{ vehicles { id dailyRateCents ownDailyRateCents retiredAt location { code openingHours } }
      taken: vehicles(pickupAt: "2040-01-02T00:00:00Z", returnAt: "2040-01-04T00:00:00Z") { id } }"""
    for _ in range(2):  # a second start changes nothing
        assert (await ask(query))["data"] == {"taken": [], "vehicles": [
            {"id": "1", "dailyRateCents": 5000, "ownDailyRateCents": 5000, "retiredAt": None, "location": {"code": "OLD", "openingHours": None}}]}
    with sqlite3.connect(db) as c:
        assert c.execute("SELECT kind, created_at, confirmation_code FROM vehicle_holds").fetchall() == [("RESERVATION", None, None)]
        assert c.execute("SELECT count(*) FROM class_rates").fetchone() == (0,)


async def test_no_secret_no_start(db, monkeypatch):
    monkeypatch.delenv("JWT_SECRET")
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        await ask("{ locations { id } }")
