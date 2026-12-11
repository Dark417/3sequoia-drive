"""Black-box helpers shared by every acceptance test.

Tests know URLs only. STACK=python (default) targets the 908x block, STACK=java the 808x block,
so the same files check both backends.
"""
import os
import pathlib
import uuid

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


# --- P3: the edge. ui-web talks only to api-gateway; the fixtures above keep calling graphql-gateway directly. ---
EDGE = f"http://localhost:{HTTP_BASE}"
LOCAL_CACHE = f"http://localhost:{HTTP_BASE + 9}"


@pytest.fixture(scope="session")
def edge() -> Gql:
    """api-gateway with nobody signed in; use `.as_user(token)` to act as somebody."""
    return Gql(EDGE)
