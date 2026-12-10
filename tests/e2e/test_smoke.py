import os

import httpx

HTTP_BASE = {"python": 9080, "java": 8080}[os.environ.get("STACK", "python")]
FLEET = f"http://localhost:{HTTP_BASE + 3}"


def test_fleet_healthz():
    assert httpx.get(f"{FLEET}/healthz", timeout=10).status_code == 200


def test_fleet_locations():
    r = httpx.post(f"{FLEET}/graphql", json={"query": "{ locations { code } }"}, timeout=10)
    assert len(r.json()["data"]["locations"]) == 4


BOOKING = f"http://localhost:{HTTP_BASE + 4}"


def test_booking_quote():
    """booking answers on its own port and reaches fleet over gRPC for the daily rate."""
    q = "{ quote(vehicleId: \"1\", pickupAt: \"2040-01-01T10:00:00Z\", returnAt: \"2040-01-03T10:00:00Z\") { days subtotalCents totalCents } }"
    r = httpx.post(f"{BOOKING}/graphql", json={"query": q}, timeout=10)
    quote = r.json()["data"]["quote"]
    assert quote["days"] == 2 and quote["totalCents"] > quote["subtotalCents"] > 0


GATEWAY = f"http://localhost:{HTTP_BASE + 1}"


def test_gateway_spans_both_subgraphs():
    """one query through the gateway reaches fleet (locations) and booking (reservations)."""
    q = "{ locations { code } reservations { id } }"
    r = httpx.post(f"{GATEWAY}/graphql", json={"query": q}, timeout=10)
    data = r.json()["data"]
    assert len(data["locations"]) == 4 and isinstance(data["reservations"], list)
