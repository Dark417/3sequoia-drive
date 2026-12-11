"""Regression for playtest F3: out-of-range ids and malformed DateTime values, through the gateway."""
import json
import os

import httpx
import pytest

HTTP_BASE = {"python": 9080, "java": 8080}[os.environ.get("STACK", "python")]
GATEWAY = f"http://localhost:{HTTP_BASE + 1}"
HUGE = "99999999999999999999"
FORBIDDEN = ("sqlite", "traceback", "not reachable")
GOOD = {"p": "2040-05-01T10:00:00Z", "r": "2040-05-03T10:00:00Z"}


def post(query: str, variables: dict | None = None) -> dict:
    r = httpx.post(f"{GATEWAY}/graphql", json={"query": query, "variables": variables or {}}, timeout=15)
    return r.json()


def code_of(body: dict) -> str | None:
    return (body["errors"][0].get("extensions") or {}).get("code")


def assert_clean(body: dict) -> None:
    text = json.dumps(body.get("errors") or []).lower()
    for word in FORBIDDEN:
        assert word not in text, f"{word!r} leaked: {body}"


def test_huge_vehicle_id_is_null():
    body = post("query($id: ID!){ vehicle(id: $id){ id } }", {"id": HUGE})
    assert "errors" not in body, body
    assert body["data"]["vehicle"] is None


def test_huge_location_id_is_empty_list():
    body = post("query($id: ID){ vehicles(locationId: $id){ id } }", {"id": HUGE})
    assert "errors" not in body, body
    assert body["data"]["vehicles"] == []


def test_huge_id_quote_is_vehicle_not_found():
    body = post("query($v:ID!,$p:DateTime!,$r:DateTime!){ quote(vehicleId:$v,pickupAt:$p,returnAt:$r){ days } }",
                {"v": HUGE, **GOOD})
    assert code_of(body) == "VEHICLE_NOT_FOUND", body
    assert_clean(body)


def test_huge_id_reservation_is_vehicle_not_found():
    body = post("mutation($v:ID!,$p:DateTime!,$r:DateTime!){ createReservation(vehicleId:$v,pickupAt:$p,returnAt:$r){ id } }",
                {"v": HUGE, **GOOD})
    assert code_of(body) == "VEHICLE_NOT_FOUND", body
    assert_clean(body)


@pytest.mark.parametrize("bad", ["garbage", "2040-05-01T10:00:00", "0000-01-01T00:00:00Z"])
def test_malformed_datetime_is_a_clean_error(bad):
    body = post("query($v:ID!,$p:DateTime!,$r:DateTime!){ quote(vehicleId:$v,pickupAt:$p,returnAt:$r){ days } }",
                {"v": "1", "p": bad, "r": GOOD["r"]})
    assert body.get("errors"), body
    assert (body.get("data") or {}).get("quote") is None
    assert_clean(body)
    assert "Invalid DateTime" in body["errors"][0]["message"], body
    assert code_of(body) == "INVALID_DATES", body
