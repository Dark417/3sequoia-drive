"""Regression for playtest F3: out-of-range ids and malformed DateTime values, through the gateway."""
import json
import os
import uuid
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
HTTP_BASE = {"python": 9080, "java": 8080}[os.environ.get("STACK", "python")]
GATEWAY = f"http://localhost:{HTTP_BASE + 1}"
HUGE = "99999999999999999999"
FORBIDDEN = ("sqlite", "traceback", "not reachable")
GOOD = {"p": "2040-05-01T10:00:00Z", "r": "2040-05-03T10:00:00Z"}


_token: list[str] = []


def token() -> str:
    """One fresh account per run: createReservation needs a signed-in customer since P2-5."""
    if not _token:
        m = "mutation($e: String!) { register(email: $e, password: \"e2e password\") { token } }"
        e = f"bad-inputs-{uuid.uuid4().hex[:12]}@example.com"
        body = httpx.post(f"{GATEWAY}/graphql", json={"query": m, "variables": {"e": e}}, timeout=15).json()
        _token.append(body["data"]["register"]["token"])
    return _token[0]


def post(query: str, variables: dict | None = None) -> dict:
    r = httpx.post(f"{GATEWAY}/graphql", json={"query": query, "variables": variables or {}},
                   headers={"Authorization": f"Bearer {token()}"}, timeout=15)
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
    assert "Invalid DateTime: expected RFC 3339 with an offset" in body["errors"][0]["message"], body
    assert code_of(body) == "INVALID_DATES", body


FLEET = f"http://localhost:{HTTP_BASE + 3}"
BOOKING = f"http://localhost:{HTTP_BASE + 4}"


@pytest.mark.parametrize("base", [FLEET, BOOKING], ids=["fleet", "booking"])
@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_no_doc_routes(base, path):
    assert httpx.get(base + path, timeout=15).status_code == 404


NOT_CANONICAL = ["007", "+7", " 7", "7.0"]


@pytest.mark.parametrize("bad", NOT_CANONICAL)
def test_non_canonical_id_create_reservation_is_vehicle_not_found(bad):
    body = post("mutation($v:ID!,$p:DateTime!,$r:DateTime!){ createReservation(vehicleId:$v,pickupAt:$p,returnAt:$r){ id } }",
                {"v": bad, **GOOD})
    assert code_of(body) == "VEHICLE_NOT_FOUND", body
    assert_clean(body)


@pytest.mark.parametrize("bad", NOT_CANONICAL)
def test_non_canonical_id_quote_is_vehicle_not_found(bad):
    body = post("query($v:ID!,$p:DateTime!,$r:DateTime!){ quote(vehicleId:$v,pickupAt:$p,returnAt:$r){ days } }",
                {"v": bad, **GOOD})
    assert code_of(body) == "VEHICLE_NOT_FOUND", body
    assert_clean(body)


@pytest.mark.parametrize("bad", NOT_CANONICAL)
def test_non_canonical_id_vehicle_is_null(bad):
    body = post("query($id: ID!){ vehicle(id: $id){ id } }", {"id": bad})
    assert "errors" not in body, body
    assert body["data"]["vehicle"] is None


@pytest.mark.parametrize("bad", ["2040-05-01t10:00:00Z", "2040-05-01 10:00:00Z", "2040-05-01T10:00Z", "2040-05-01T10:00:00+0530"])
def test_non_rfc3339_datetime_is_invalid_dates(bad):
    body = post("query($v:ID!,$p:DateTime!,$r:DateTime!){ quote(vehicleId:$v,pickupAt:$p,returnAt:$r){ days } }",
                {"v": "1", "p": bad, "r": GOOD["r"]})
    assert code_of(body) == "INVALID_DATES", body


QUOTE = "query($v:ID!,$p:DateTime!,$r:DateTime!){ quote(vehicleId:$v,pickupAt:$p,returnAt:$r){ days } }"


@pytest.mark.parametrize("bad", ["2040-05-01T10:00:00+18:01", "2040-05-01T10:00:00+23:59", "2040-05-01T10:00:00-18:01"])
def test_offset_beyond_18_hours_is_invalid_dates(bad):
    body = post(QUOTE, {"v": "1", "p": bad, "r": GOOD["r"]})
    assert code_of(body) == "INVALID_DATES", body


@pytest.mark.parametrize("good", ["2040-05-01T10:00:00+18:00", "2040-05-01T10:00:00-18:00"])
def test_offset_of_exactly_18_hours_is_accepted(good):
    body = post(QUOTE, {"v": "1", "p": good, "r": "2040-05-04T10:00:00Z"})
    assert not body.get("errors"), body


def contract_description() -> str:
    text = (ROOT / "contracts/graphql/fleet.graphqls").read_text(encoding="utf8")
    before = text[: text.index("scalar DateTime")].rstrip()
    return before[:-3].rsplit('"""', 1)[1].strip()


@pytest.mark.parametrize("base", [FLEET, BOOKING], ids=["fleet", "booking"])
def test_served_datetime_description_equals_contract(base):
    r = httpx.post(base + "/graphql", json={"query": '{ __type(name:"DateTime"){ description } }'}, timeout=15)
    assert r.json()["data"]["__type"]["description"].strip() == contract_description()
