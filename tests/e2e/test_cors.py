"""The gateway sends no CORS headers: the UI and the gateway share one origin (Vite proxy)."""
import os

import httpx

HTTP_BASE = {"python": 9080, "java": 8080}[os.environ.get("STACK", "python")]
GATEWAY = f"http://localhost:{HTTP_BASE + 1}/graphql"
EVIL = {"Origin": "https://evil.example"}


def test_request_from_another_origin_gets_no_cors_headers():
    r = httpx.post(GATEWAY, json={"query": "{ __typename }"}, headers=EVIL, timeout=10)
    assert r.status_code == 200
    assert "access-control-allow-origin" not in r.headers
    assert "access-control-allow-credentials" not in r.headers


def test_preflight_gets_no_cors_headers():
    r = httpx.options(
        GATEWAY,
        headers={**EVIL, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"},
        timeout=10,
    )
    assert "access-control-allow-origin" not in r.headers
    assert "access-control-allow-credentials" not in r.headers
