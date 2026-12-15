import os

import httpx

HTTP_BASE = {"python": 9080, "java": 8080}[os.environ.get("STACK", "python")]
FLEET = f"http://localhost:{HTTP_BASE + 3}"


def test_fleet_healthz():
    assert httpx.get(f"{FLEET}/healthz", timeout=10).status_code == 200


def test_fleet_locations():
    r = httpx.post(f"{FLEET}/graphql", json={"query": "{ locations { code } }"}, timeout=10)
    assert len(r.json()["data"]["locations"]) == 4


LOCAL_CACHE = f"http://localhost:{HTTP_BASE + 9}"


def test_local_cache_counts():
    """local-cache answers on its own port: a limit of 1 allows the first request and refuses the second."""
    import uuid
    body = {"key": f"smoke-{uuid.uuid4().hex}", "rules": [{"limit": 1, "window_ms": 60000}]}
    assert httpx.get(f"{LOCAL_CACHE}/healthz", timeout=10).status_code == 200
    first = httpx.post(f"{LOCAL_CACHE}/v1/record", json=body, timeout=10).json()
    second = httpx.post(f"{LOCAL_CACHE}/v1/record", json=body, timeout=10).json()
    assert first == {"allowed": True, "retry_after_ms": 0}
    assert second["allowed"] is False and 0 < second["retry_after_ms"] <= 60000


BOOKING = f"http://localhost:{HTTP_BASE + 4}"


def test_booking_quote():
    """booking answers on its own port and reaches fleet over gRPC for the daily rate."""
    q = "{ quote(vehicleId: \"1\", pickupAt: \"2040-01-01T10:00:00Z\", returnAt: \"2040-01-03T10:00:00Z\") { days subtotalCents totalCents } }"
    r = httpx.post(f"{BOOKING}/graphql", json={"query": q}, timeout=10)
    quote = r.json()["data"]["quote"]
    assert quote["days"] == 2 and quote["totalCents"] > quote["subtotalCents"] > 0


USER = f"http://localhost:{HTTP_BASE + 2}"


def test_user_register_and_me():
    """user-service answers on its own port: register returns a token that `me` accepts."""
    import uuid
    e = f"smoke-{uuid.uuid4().hex[:12]}@example.com"
    m = "mutation($e: String!) { register(email: $e, password: \"smoke password\") { token user { id email } } }"
    made = httpx.post(f"{USER}/graphql", json={"query": m, "variables": {"e": e}}, timeout=10).json()["data"]["register"]
    me = httpx.post(f"{USER}/graphql", json={"query": "{ me { id email } }"}, headers={"Authorization": f"Bearer {made['token']}"}, timeout=10)
    assert me.json()["data"]["me"] == made["user"] and made["user"]["email"] == e


GATEWAY = f"http://localhost:{HTTP_BASE + 1}"


def sign_up(base: str) -> str:
    """Registers a fresh account and returns its token (booking needs a signed-in customer since P2-5)."""
    import uuid
    m = "mutation($e: String!) { register(email: $e, password: \"e2e password\") { token } }"
    e = f"e2e-{uuid.uuid4().hex[:12]}@example.com"
    return httpx.post(f"{base}/graphql", json={"query": m, "variables": {"e": e}}, timeout=10).json()["data"]["register"]["token"]


def test_gateway_spans_both_subgraphs():
    """one query through the gateway reaches fleet (locations) and booking (reservations)."""
    q = "{ locations { code } reservations { id } }"
    headers = {"Authorization": f"Bearer {sign_up(GATEWAY)}"}
    r = httpx.post(f"{GATEWAY}/graphql", json={"query": q}, headers=headers, timeout=10)
    data = r.json()["data"]
    assert len(data["locations"]) == 4 and isinstance(data["reservations"], list)


def test_gateway_register_and_me_with_and_without_token():
    """register through the gateway (user subgraph); `me` returns the same user with the token and null without."""
    import uuid
    e = f"gw-{uuid.uuid4().hex[:12]}@example.com"
    m = "mutation($e: String!) { register(email: $e, password: \"gateway password\") { token user { id email } } }"
    made = httpx.post(f"{GATEWAY}/graphql", json={"query": m, "variables": {"e": e}}, timeout=10).json()["data"]["register"]
    q = {"query": "{ me { id email } }"}
    with_token = httpx.post(f"{GATEWAY}/graphql", json=q, headers={"Authorization": f"Bearer {made['token']}"}, timeout=10)
    assert with_token.json()["data"]["me"] == made["user"] and made["user"]["email"] == e
    assert httpx.post(f"{GATEWAY}/graphql", json=q, timeout=10).json()["data"]["me"] is None
