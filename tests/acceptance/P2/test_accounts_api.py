"""P2 exit criteria for accounts (Requirements F3.1 to F3.3, F4.1).

Black box: HTTP only. Contracts: contracts/graphql/user.graphqls, contracts/graphql/booking.graphqls.
Every test makes its own accounts, so the tests pass against a stack that already has data.
"""
import base64
import hashlib
import hmac
import json
import random
import re
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from graphql import GraphQLEnumType, GraphQLObjectType, build_schema

from conftest import PASSWORD, REPO, USER, new_customer

REGISTER = "mutation($e: String!, $p: String!) { register(email: $e, password: $p) { token user { id email } } }"
LOGIN = "mutation($e: String!, $p: String!) { login(email: $e, password: $p) { token user { id email } } }"
ME = "{ me { id email } }"
CREATE = "mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { confirmationCode status customer { id } } }"
CANCEL = "mutation($c: String!) { cancelReservation(confirmationCode: $c) { status } }"
ONE = "query($c: String!) { reservation(confirmationCode: $c) { confirmationCode status } }"
MINE = "{ reservations { confirmationCode } }"
QUOTE = "query($v: ID!, $p: DateTime!, $r: DateTime!) { quote(vehicleId: $v, pickupAt: $p, returnAt: $r) { totalCents } }"


def email() -> str:
    return f"t-{uuid.uuid4().hex[:16]}@example.com"


def window() -> dict:
    start = datetime(2035, 1, 1, tzinfo=timezone.utc) + random.randrange(50 * 365 * 24) * timedelta(hours=1)
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    return {"p": start.strftime(fmt), "r": (start + timedelta(days=2)).strftime(fmt)}


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def claims(token: str) -> dict:
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


def forged(sub: str, alg: str = "HS256", key: bytes = b"not-the-real-secret") -> str:
    head = b64(json.dumps({"alg": alg, "typ": "JWT"}).encode())
    body = b64(json.dumps({"sub": sub, "iat": int(time.time()), "exp": int(time.time()) + 3600}).encode())
    sig = b64(hmac.new(key, f"{head}.{body}".encode(), hashlib.sha256).digest()) if alg != "none" else ""
    return f"{head}.{body}.{sig}"


def tampered(token: str) -> str:
    """The same token with one character of the signature changed."""
    head, body, sig = token.split(".")
    return f"{head}.{body}.{'B' if sig[0] == 'A' else 'A'}{sig[1:]}"


@pytest.fixture(scope="module")
def vehicle_id(gw) -> str:
    return gw("{ vehicles { id } }")["vehicles"][0]["id"]


# --- service rules -------------------------------------------------------------------------
def test_healthz_and_no_other_routes():
    assert httpx.get(f"{USER}/healthz", timeout=5).status_code == 200
    for path in ("/", "/docs", "/redoc", "/openapi.json", "/users", "/login", "/api/users"):
        assert httpx.get(f"{USER}{path}", timeout=5).status_code == 404, path


def test_user_is_a_federation_subgraph(users):
    sdl = users("{ _service { sdl } }")["_service"]["sdl"]
    assert "@key" in sdl and "User" in sdl


def _type_ref(t: dict) -> str:
    if t["kind"] == "NON_NULL":
        return _type_ref(t["ofType"]) + "!"
    if t["kind"] == "LIST":
        return "[" + _type_ref(t["ofType"]) + "]"
    return t["name"]


TYPE_QUERY = """
query($n: String!) { __type(name: $n) {
  enumValues { name }
  fields { name
    args { name type { ...T } }
    type { ...T } } } }
fragment T on __Type { kind name ofType { kind name ofType { kind name ofType { kind name } } } }
"""


def test_user_schema_matches_contract(users):
    """Also proves there is no way to read a password or its hash: the contract has no such field."""
    sdl = (REPO / "contracts/graphql/user.graphqls").read_text()
    contract = build_schema(re.sub(r"@key\([^)]*\)", "", sdl[sdl.index("type Query"):]))
    for name, t in contract.type_map.items():
        if name.startswith("__") or not isinstance(t, (GraphQLObjectType, GraphQLEnumType)):
            continue
        served = users(TYPE_QUERY, {"n": name})["__type"]
        assert served is not None, f"type {name} is missing"
        if isinstance(t, GraphQLEnumType):
            assert {v["name"] for v in served["enumValues"]} == set(t.values), name
            continue
        got = {f["name"]: f for f in served["fields"] if not f["name"].startswith("_")}
        assert set(got) == set(t.fields), f"fields of {name}"
        for fname, f in t.fields.items():
            assert _type_ref(got[fname]["type"]) == str(f.type), f"{name}.{fname}"
            got_args = {a["name"]: _type_ref(a["type"]) for a in got[fname]["args"]}
            assert got_args == {a: str(arg.type) for a, arg in f.args.items()}, f"args of {name}.{fname}"


# --- F3.1: register, sign in, sign out -----------------------------------------------------
@pytest.mark.parametrize("entry", ["users", "anon_gw"])
def test_register_signs_in(entry, request):
    api = request.getfixturevalue(entry)
    e = email()
    made = api(REGISTER, {"e": e, "p": PASSWORD})["register"]
    assert made["user"]["email"] == e and made["user"]["id"]
    assert api.as_user(made["token"])(ME)["me"] == made["user"]


def test_email_is_trimmed_and_lowercased(users):
    e = email()
    made = users(REGISTER, {"e": f"  {e.upper()} ", "p": PASSWORD})["register"]
    assert made["user"]["email"] == e
    assert users.error_code(REGISTER, {"e": e, "p": PASSWORD}) == "EMAIL_TAKEN"
    assert users.error_code(REGISTER, {"e": e.upper(), "p": "another password"}) == "EMAIL_TAKEN"
    assert users(LOGIN, {"e": e.title(), "p": PASSWORD})["login"]["user"] == made["user"]


@pytest.mark.parametrize("bad", ["", "plain", "no-at.example.com", "two@@example.com", "a@b", "a b@example.com", "x" * 250 + "@example.com"])
def test_invalid_email(users, bad):
    assert users.error_code(REGISTER, {"e": bad, "p": PASSWORD}) == "INVALID_EMAIL"


@pytest.mark.parametrize("bad", [
    "a@example..com", "a@example.com.", "a@.example.com", ".a@example.com", "a.@example.com", "a..b@example.com",
    "a@-example.com", "a@example-.com", "a@example.c", "a@example.c0m", "a@127.0.0.1", "x" * 65 + "@example.com",
    "a\u200b@example.com", "a\x00@example.com", "a\u202e@example.com", "\u00fc@example.com", "a@ex\u00e4mple.com",
    "<script>alert(1)</script>@example.com", "a<b>@example.com", '"quoted"@example.com', "a@b@example.com",
])
def test_invalid_email_strict_rules(users, bad):
    """Playtest 261210-2159 F3: look-alike and control characters must not make accounts."""
    assert users.error_code(REGISTER, {"e": bad, "p": PASSWORD}) == "INVALID_EMAIL"


def test_ordinary_email_shapes_are_accepted(users):
    tag = uuid.uuid4().hex[:10]
    for e in (f"first.last+{tag}@sub.example.co", f"a_b%c-{tag}@x1.example-site.org", f"{tag}@example.museum"):
        assert users(REGISTER, {"e": e.upper(), "p": PASSWORD})["register"]["user"]["email"] == e


@pytest.mark.parametrize("bad", ["", "short", "1234567", "x" * 129])
def test_weak_password(users, bad):
    assert users.error_code(REGISTER, {"e": email(), "p": bad}) == "WEAK_PASSWORD"


def test_register_checks_in_the_documented_order(users):
    taken = new_customer()["user"]["email"]
    assert users.error_code(REGISTER, {"e": "nope", "p": "short"}) == "INVALID_EMAIL"
    assert users.error_code(REGISTER, {"e": taken, "p": "short"}) == "WEAK_PASSWORD"


def test_password_boundaries_are_accepted(users):
    for p in ("x" * 8, "y" * 128, "pass word with spaces and ünïcödé"):
        e = email()
        users(REGISTER, {"e": e, "p": p})
        assert users(LOGIN, {"e": e, "p": p})["login"]["user"]["email"] == e


def test_login(users):
    c = new_customer()
    again = users(LOGIN, {"e": c["user"]["email"], "p": c["password"]})["login"]
    assert again["user"] == c["user"]
    assert users.as_user(again["token"])(ME)["me"] == c["user"]


def test_login_failures_look_the_same(users):
    c = new_customer()
    wrong = users.raw(LOGIN, {"e": c["user"]["email"], "p": c["password"] + "x"})["errors"][0]
    unknown = users.raw(LOGIN, {"e": email(), "p": c["password"]})["errors"][0]
    assert wrong["extensions"]["code"] == unknown["extensions"]["code"] == "INVALID_CREDENTIALS"
    assert wrong["message"] == unknown["message"]  # no hint about which accounts exist
    assert users.error_code(LOGIN, {"e": c["user"]["email"], "p": ""}) == "INVALID_CREDENTIALS"


def test_two_registrations_of_one_email_at_once(users):
    from concurrent.futures import ThreadPoolExecutor
    e = email()
    with ThreadPoolExecutor(8) as pool:
        bodies = list(pool.map(lambda _: users.raw(REGISTER, {"e": e, "p": PASSWORD}), range(8)))
    ok = [b for b in bodies if "errors" not in b]
    codes = {b["errors"][0]["extensions"]["code"] for b in bodies if "errors" in b}
    assert len(ok) == 1 and codes == {"EMAIL_TAKEN"}, bodies


def test_token_is_a_jwt_for_24_hours(users):
    c = new_customer()
    head = json.loads(base64.urlsafe_b64decode(c["token"].split(".")[0] + "=="))
    body = claims(c["token"])
    assert head["alg"] == "HS256" and len(c["token"].split(".")) == 3
    assert body["sub"] == c["user"]["id"]
    assert body["exp"] - body["iat"] == 24 * 3600 and abs(body["iat"] - time.time()) < 120
    assert "email" not in body and "password" not in json.dumps(body)


@pytest.mark.parametrize("entry", ["users", "anon_gw"])
def test_me_is_null_when_nobody_is_signed_in(entry, request):
    api = request.getfixturevalue(entry)
    c = new_customer()
    assert api(ME)["me"] is None
    for bad in ("garbage", tampered(c["token"]), forged(c["user"]["id"]), forged(c["user"]["id"], alg="none"), c["token"] + "."):
        assert api.as_user(bad)(ME)["me"] is None, bad


# --- F3.2: booking needs a customer, browsing does not --------------------------------------
@pytest.mark.parametrize("entry", ["anon_gw", "anon_booking"])
def test_booking_needs_a_signed_in_customer(entry, request, vehicle_id):
    api = request.getfixturevalue(entry)
    c = new_customer()
    w = window()
    bad_tokens = [None, "garbage", forged(c["user"]["id"]), forged(c["user"]["id"], alg="none"), tampered(c["token"])]
    for t in bad_tokens:
        who = api.as_user(t)
        assert who.error_code(CREATE, {"v": vehicle_id, **w}) == "UNAUTHENTICATED", t
        assert who.error_code(MINE) == "UNAUTHENTICATED", t
        assert who.error_code(ONE, {"c": "SQ-AAAAAA"}) == "UNAUTHENTICATED", t
        assert who.error_code(CANCEL, {"c": "SQ-AAAAAA"}) == "UNAUTHENTICATED", t
    # nothing was held by the refused attempts
    assert api.as_user(c["token"])(CREATE, {"v": vehicle_id, **w})["createReservation"]["status"] == "CONFIRMED"


def test_unauthenticated_wins_over_input_errors(anon_gw):
    assert anon_gw.error_code(CREATE, {"v": "999999", "p": "2040-01-02T10:00:00Z", "r": "2040-01-01T10:00:00Z"}) == "UNAUTHENTICATED"


def test_browsing_and_quotes_need_no_account(anon_gw, vehicle_id):
    assert len(anon_gw("{ vehicles { id } locations { id } }")["vehicles"]) >= 20
    assert anon_gw(QUOTE, {"v": vehicle_id, **window()})["quote"]["totalCents"] > 0


def test_a_forged_token_for_user_1_is_nobody(anon_gw):
    """A correctly shaped token signed with another key must never act as user 1."""
    assert anon_gw.as_user(forged("1"))(ME)["me"] is None
    assert anon_gw.as_user(forged("1")).error_code(MINE) == "UNAUTHENTICATED"


# --- F3.3 / F4.1: my reservations are mine only ---------------------------------------------
def test_customers_see_and_cancel_only_their_own(anon_gw, vehicle_id):
    a, b = new_customer(), new_customer()
    as_a, as_b = anon_gw.as_user(a["token"]), anon_gw.as_user(b["token"])
    w = window()
    made = as_a(CREATE, {"v": vehicle_id, **w})["createReservation"]
    code = made["confirmationCode"]
    assert made["customer"]["id"] == a["user"]["id"]

    assert [r["confirmationCode"] for r in as_a(MINE)["reservations"]] == [code]
    assert as_b(MINE)["reservations"] == []
    assert as_b(ONE, {"c": code})["reservation"] is None
    assert as_b.error_code(CANCEL, {"c": code}) == "RESERVATION_NOT_FOUND"  # same answer as for a code that never existed
    assert as_a(ONE, {"c": code})["reservation"]["status"] == "CONFIRMED"

    # the vehicle is still taken for everybody
    assert as_b.error_code(CREATE, {"v": vehicle_id, **w}) == "VEHICLE_UNAVAILABLE"
    assert as_a(CANCEL, {"c": code})["cancelReservation"]["status"] == "CANCELLED"
    mine = as_b(CREATE, {"v": vehicle_id, **w})["createReservation"]
    assert mine["customer"]["id"] == b["user"]["id"]
    assert as_a(ONE, {"c": mine["confirmationCode"]})["reservation"] is None


def test_the_same_rules_hold_on_the_booking_subgraph_directly(anon_booking, vehicle_id):
    a, b = new_customer(), new_customer()
    code = anon_booking.as_user(a["token"])(CREATE, {"v": vehicle_id, **window()})["createReservation"]["confirmationCode"]
    as_b = anon_booking.as_user(b["token"])
    assert as_b(MINE)["reservations"] == [] and as_b(ONE, {"c": code})["reservation"] is None
    assert as_b.error_code(CANCEL, {"c": code}) == "RESERVATION_NOT_FOUND"


def test_signing_in_again_keeps_my_reservations(anon_gw, users, vehicle_id):
    a = new_customer()
    code = anon_gw.as_user(a["token"])(CREATE, {"v": vehicle_id, **window()})["createReservation"]["confirmationCode"]
    again = users(LOGIN, {"e": a["user"]["email"], "p": a["password"]})["login"]["token"]
    assert [r["confirmationCode"] for r in anon_gw.as_user(again)(MINE)["reservations"]] == [code]


# --- exit: one query, three subgraphs --------------------------------------------------------
def test_one_query_spans_three_subgraphs(anon_gw, vehicle_id):
    a = new_customer()
    as_a = anon_gw.as_user(a["token"])
    code = as_a(CREATE, {"v": vehicle_id, **window()})["createReservation"]["confirmationCode"]
    data = as_a("""{ me { email }
      reservations { confirmationCode customer { id email } vehicle { make model location { code name } } } }""")
    assert data["me"]["email"] == a["user"]["email"]
    (r,) = data["reservations"]
    assert r["confirmationCode"] == code
    assert r["customer"] == {"id": a["user"]["id"], "email": a["user"]["email"]}  # booking -> user
    assert r["vehicle"]["make"] and r["vehicle"]["location"]["code"]  # booking -> fleet
