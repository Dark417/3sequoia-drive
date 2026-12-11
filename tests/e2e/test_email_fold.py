"""Regression for playtest N4: characters that lowercase into ASCII (Kelvin sign) are not valid email characters."""
import os

import httpx
import pytest

HTTP_BASE = {"python": 9080, "java": 8080}[os.environ.get("STACK", "python")]
GATEWAY = f"http://localhost:{HTTP_BASE + 1}"
REGISTER = 'mutation($e: String!) { register(email: $e, password: "e2e password") { token } }'


@pytest.mark.parametrize("email", ["K@example.com", "kelvin@example.Kom"])
def test_kelvin_sign_is_invalid_email(email):
    r = httpx.post(f"{GATEWAY}/graphql", json={"query": REGISTER, "variables": {"e": email}}, timeout=15)
    assert r.json()["errors"][0]["extensions"]["code"] == "INVALID_EMAIL"
