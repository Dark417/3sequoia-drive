import os

import httpx

HTTP_BASE = {"python": 9080, "java": 8080}[os.environ.get("STACK", "python")]
FLEET = f"http://localhost:{HTTP_BASE + 3}"


def test_fleet_healthz():
    assert httpx.get(f"{FLEET}/healthz", timeout=10).status_code == 200


def test_fleet_locations():
    r = httpx.post(f"{FLEET}/graphql", json={"query": "{ locations { code } }"}, timeout=10)
    assert len(r.json()["data"]["locations"]) == 4
