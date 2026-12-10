"""Black-box helpers shared by every acceptance test.

Tests know URLs only. STACK=python (default) targets the 908x block, STACK=java the 808x block,
so the same files check both backends.
"""
import os
import pathlib

import httpx
import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
HTTP_BASE = {"python": 9080, "java": 8080}[os.environ.get("STACK", "python")]
FLEET = f"http://localhost:{HTTP_BASE + 3}"


class Gql:
    def __init__(self, base: str):
        self.base = base

    def raw(self, query: str, variables: dict | None = None) -> dict:
        r = httpx.post(f"{self.base}/graphql", json={"query": query, "variables": variables or {}}, timeout=10)
        assert r.headers["content-type"].startswith("application/"), r.text
        return r.json()

    def __call__(self, query: str, variables: dict | None = None) -> dict:
        body = self.raw(query, variables)
        assert "errors" not in body, body["errors"]
        return body["data"]


@pytest.fixture(scope="session")
def fleet() -> Gql:
    return Gql(FLEET)
