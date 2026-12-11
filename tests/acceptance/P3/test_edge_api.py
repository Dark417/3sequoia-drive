"""P3 exit criteria for the edge (Requirements N6; Roadmap P3; Design Doc 4.9).

Black box: HTTP only, through api-gateway (EDGE). Each rate-limit test uses fresh accounts, so its counters
start at zero and the tests do not disturb each other or the rest of the suite.
The "kill one upstream replica" criterion needs process control; `scripts/verify.py phase P3` runs it.
"""
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from conftest import EDGE, LOCAL_CACHE, PASSWORD, new_customer

ME = "{ me { id email } }"
LOGIN = "mutation($e: String!, $p: String!) { login(email: $e, password: $p) { token user { id } } }"
PING = "{ __typename }"


def post(query: str, variables: dict | None = None, token: str | None = None, **kw) -> httpx.Response:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return httpx.post(f"{EDGE}/graphql", json={"query": query, "variables": variables or {}}, headers=headers, timeout=15, **kw)


def code_of(r: httpx.Response) -> str | None:
    errors = r.json().get("errors") or [{}]
    return (errors[0].get("extensions") or {}).get("code")


# --- routing ---------------------------------------------------------------------------------
def test_healthz():
    assert httpx.get(f"{EDGE}/healthz", timeout=5).status_code == 200
    assert httpx.get(f"{LOCAL_CACHE}/healthz", timeout=5).status_code == 200


@pytest.mark.parametrize("method,path", [
    ("GET", "/"), ("GET", "/graphql"), ("PUT", "/graphql"), ("DELETE", "/graphql"), ("POST", "/"), ("POST", "/healthz"),
    ("GET", "/docs"), ("GET", "/openapi.json"), ("GET", "/readiness"), ("POST", "/graphql/extra"), ("GET", "/v1/record"),
    ("POST", "/v1/record"), ("GET", "/api/vehicles"),
])
def test_only_the_route_table_is_served(method, path):
    r = httpx.request(method, f"{EDGE}{path}", timeout=5)
    assert r.status_code == 404, (method, path, r.status_code)


def test_the_whole_product_works_through_the_edge(edge):
    c = new_customer()
    me = edge.as_user(c["token"])
    assert len(edge("{ vehicles { id } }")["vehicles"]) >= 20  # browsing needs no account
    assert me(ME)["me"] == c["user"]
    made = me("""mutation { createReservation(vehicleId: "3", pickupAt: "%s", returnAt: "%s") {
      confirmationCode customer { email } vehicle { make location { code } } } }""" % window())["createReservation"]
    assert made["customer"]["email"] == c["user"]["email"] and made["vehicle"]["location"]["code"]
    assert [r["confirmationCode"] for r in me("{ reservations { confirmationCode } }")["reservations"]] == [made["confirmationCode"]]


def window() -> tuple[str, str]:
    import random
    from datetime import datetime, timedelta, timezone
    start = datetime(2035, 1, 1, tzinfo=timezone.utc) + random.randrange(50 * 365 * 24) * timedelta(hours=1)
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    return start.strftime(fmt), (start + timedelta(days=2)).strftime(fmt)


def test_business_errors_pass_through_unchanged(edge):
    r = post("mutation { login(email: \"nobody-%s@example.com\", password: \"wrong password\") { token } }" % uuid.uuid4().hex[:8])
    assert r.status_code == 200 and code_of(r) == "INVALID_CREDENTIALS"
    assert r.headers["content-type"].startswith("application/")


def test_a_bad_token_is_nobody_not_an_error(edge):
    c = new_customer()
    for bad in ("garbage", c["token"][:-3] + ("AAA" if not c["token"].endswith("AAA") else "BBB"), "a.b.c"):
        assert edge.as_user(bad)(ME)["me"] is None
        assert edge.as_user(bad).error_code("{ reservations { id } }") == "UNAUTHENTICATED"


def test_oversized_bodies_are_refused():
    r = httpx.post(f"{EDGE}/graphql", content=b'{"query":"{ __typename }","pad":"' + b"x" * 200_000 + b'"}',
                   headers={"content-type": "application/json"}, timeout=10)
    assert r.status_code == 413
    assert post(PING).status_code == 200  # and the gateway is still fine


# --- load balancing ----------------------------------------------------------------------------
def test_requests_alternate_between_two_upstream_replicas():
    seen = [post(PING).headers.get("x-upstream") for _ in range(10)]
    assert all(seen), "every proxied answer names the replica that served it"
    assert len(set(seen)) == 2, seen
    assert sorted(seen.count(u) for u in set(seen)) == [5, 5], seen  # round robin, one client, no failures


# --- N6: rate limit per signed-in customer (600 per 60 s, burst 100 per second) ----------------
def test_a_burst_over_the_limit_gets_429_and_recovers_and_others_are_not_affected():
    noisy, quiet = new_customer(), new_customer()
    with ThreadPoolExecutor(60) as pool:
        answers = list(pool.map(lambda _: post(PING, token=noisy["token"]), range(400)))
    ok = [r for r in answers if r.status_code == 200]
    limited = [r for r in answers if r.status_code == 429]
    assert len(ok) + len(limited) == 400, {r.status_code for r in answers}
    assert len(ok) >= 100, "the first 100 within a second are always allowed"
    assert limited, "400 requests from one customer in a moment must hit the burst limit of 100 per second"
    for r in limited:
        assert code_of(r) == "RATE_LIMITED"
        assert 1 <= int(r.headers["retry-after"]) <= 60
        assert r.headers["content-type"].startswith("application/json")

    # N6: "does not drag others down": another customer and an anonymous visitor are served at that very moment
    assert post(ME, token=quiet["token"]).json()["data"]["me"]["id"] == quiet["user"]["id"]
    assert post("{ locations { id } }").status_code == 200

    # the window slides: after Retry-After the same customer is served again
    time.sleep(int(limited[-1].headers["retry-after"]) + 0.2)
    assert post(ME, token=noisy["token"]).json()["data"]["me"]["id"] == noisy["user"]["id"]


def test_refused_requests_are_not_counted():
    """A client that keeps retrying while limited must still get out once the window slides."""
    c = new_customer()
    with ThreadPoolExecutor(40) as pool:
        list(pool.map(lambda _: post(PING, token=c["token"]), range(200)))
    deadline = time.time() + 1.0
    while time.time() < deadline:  # hammer for a second: mostly refused
        post(PING, token=c["token"])
    time.sleep(1.3)
    assert post(PING, token=c["token"]).status_code == 200


# --- login attempts: 10 per email per 60 s (user-service; P2 evaluator's requirement) -----------
def attempt(email: str, password: str) -> str | None:
    """None when the login worked, else the error code."""
    r = post(LOGIN, {"e": email, "p": password})
    assert r.status_code == 200, r.text  # a business error, not an HTTP error
    return None if "errors" not in r.json() else code_of(r)


def test_ten_login_attempts_per_email_then_rate_limited_even_with_the_right_password():
    victim, other = new_customer(), new_customer()
    email = victim["user"]["email"]
    assert [attempt(email, "wrong password %d" % i) for i in range(10)] == ["INVALID_CREDENTIALS"] * 10
    assert attempt(email, "wrong password 11") == "RATE_LIMITED"
    assert attempt(email, victim["password"]) == "RATE_LIMITED"  # the guess that would have worked
    assert attempt(f"  {email.upper()} ", victim["password"]) == "RATE_LIMITED"  # same account, other spelling
    assert attempt(other["user"]["email"], other["password"]) is None  # nobody else is affected
    # the account still works for whoever is already signed in
    assert post(ME, token=victim["token"]).json()["data"]["me"]["id"] == victim["user"]["id"]


def test_successful_logins_count_too():
    c = new_customer()
    assert [attempt(c["user"]["email"], c["password"]) for _ in range(10)] == [None] * 10
    assert attempt(c["user"]["email"], c["password"]) == "RATE_LIMITED"


def test_many_logins_in_one_request_are_counted_one_by_one():
    """Aliases must not turn one request into a hundred guesses."""
    c = new_customer()
    email = c["user"]["email"]
    fields = " ".join(f'a{i}: login(email: "{email}", password: "guess number {i}") {{ token }}' for i in range(5))  # 5 is the most one request may carry
    body = post("mutation { %s }" % fields).json()
    codes = [(e.get("extensions") or {}).get("code") for e in body["errors"]]
    checked = codes.count("INVALID_CREDENTIALS")  # how many passwords this one request got to try
    assert 1 <= checked <= 5 and set(codes) <= {"INVALID_CREDENTIALS", "RATE_LIMITED"}, codes
    after = [attempt(email, "another guess %d" % i) for i in range(11)]
    assert after.count("INVALID_CREDENTIALS") == 10 - checked, (checked, after)  # the budget is 10 in total
    assert attempt(email, c["password"]) == "RATE_LIMITED"


def test_six_logins_in_one_request_are_refused_and_cost_no_attempt():
    """Evaluator P3, problem 5: more than 5 guesses in one request never reach the login check."""
    c = new_customer()
    email = c["user"]["email"]
    fields = " ".join(f'a{i}: login(email: "{email}", password: "guess number {i}") {{ token }}' for i in range(6))
    r = post("mutation { %s }" % fields)
    assert code_of(r) == "TOO_MANY_MUTATIONS" and not r.json().get("data"), r.text[:300]
    assert [attempt(email, "another guess %d" % i) for i in range(10)] == ["INVALID_CREDENTIALS"] * 10  # budget untouched
    assert attempt(email, c["password"]) == "RATE_LIMITED"


def test_the_login_limit_also_holds_when_the_edge_is_bypassed():
    from conftest import USER, Gql
    c = new_customer()
    users = Gql(USER)
    codes = [users.error_code(LOGIN, {"e": c["user"]["email"], "p": "wrong"}) for _ in range(11)]
    assert codes == ["INVALID_CREDENTIALS"] * 10 + ["RATE_LIMITED"]


def test_unknown_and_invalid_emails():
    ghost = f"ghost-{uuid.uuid4().hex[:10]}@example.com"
    codes = [attempt(ghost, "whatever password") for _ in range(11)]
    assert codes == ["INVALID_CREDENTIALS"] * 10 + ["RATE_LIMITED"]  # same behaviour as a real account: no hint
    assert [attempt("not-an-email", "whatever password") for _ in range(12)] == ["INVALID_CREDENTIALS"] * 12


def test_registering_is_not_login_limited():
    from conftest import REGISTER
    for _ in range(12):
        assert post(REGISTER, {"e": f"t-{uuid.uuid4().hex[:16]}@example.com", "p": PASSWORD}).json()["data"]["register"]["token"]


# --- playtest round 1 (reports/playtest/261211-0133): F2, one request must not stall the gateway -------------
def _answers_quickly(query: str, seconds: float) -> httpx.Response:
    started = time.monotonic()
    r = post(query)
    assert time.monotonic() - started < seconds, f"took {time.monotonic() - started:.1f} s"
    return r


def test_an_oversized_query_is_refused_quickly_and_others_are_still_served():
    flood = "{ %s }" % " ".join(f"a{i}: vehicles {{ id }}" for i in range(2500))  # about 46 KB, under the 100 KB cap
    r = _answers_quickly(flood, 3)
    body = r.json()
    assert r.status_code in (200, 400) and body.get("errors") and not body.get("data"), (r.status_code, r.text[:200])
    for _ in range(4):  # both replicas answer a normal query right away
        ok = _answers_quickly("{ vehicles { id } }", 2)
        assert ok.status_code == 200 and len(ok.json()["data"]["vehicles"]) >= 20


def test_the_queries_the_product_uses_still_pass(edge):
    c = new_customer()
    me = edge.as_user(c["token"])
    listed = me("""{ vehicles { id make model year vehicleClass seats transmission dailyRateCents
      location { id code name city state } } locations { id code name city state } me { id email }
      reservations { confirmationCode status pickupAt returnAt totalCents
        vehicle { make model location { code name } } customer { email } } }""")
    assert len(listed["vehicles"]) >= 20 and listed["me"] == c["user"]


# --- playtest round 2 (reports/playtest/261211-0208): N2, a mutation request carries at most 5 root fields ---
def _exists(email: str) -> bool:
    return attempt(email, PASSWORD) is None


def _registers(emails: list[str]) -> str:
    return " ".join(f'a{i}: register(email: "{e}", password: "{PASSWORD}") {{ token }}' for i, e in enumerate(emails))


def test_a_mutation_with_more_than_five_fields_is_refused_as_a_whole():
    emails = [f"bulk-{uuid.uuid4().hex[:12]}-{i}@example.com" for i in range(6)]
    r = _answers_quickly("mutation { %s }" % _registers(emails), 2)
    body = r.json()
    assert r.status_code in (200, 400) and code_of(r) == "TOO_MANY_MUTATIONS" and not body.get("data"), r.text[:300]
    assert [_exists(e) for e in emails] == [False] * 6  # nothing ran, not even the first five

    many = [f"bulk-{uuid.uuid4().hex[:12]}-{i}@example.com" for i in range(60)]
    assert code_of(_answers_quickly("mutation { %s }" % _registers(many), 2)) == "TOO_MANY_MUTATIONS"
    assert not any(_exists(e) for e in many[:3] + many[-3:])


def test_five_mutation_fields_in_one_request_are_fine():
    emails = [f"five-{uuid.uuid4().hex[:12]}-{i}@example.com" for i in range(5)]
    body = post("mutation { %s }" % _registers(emails)).json()
    assert "errors" not in body and all(body["data"][f"a{i}"]["token"] for i in range(5)), body


def test_fragments_and_other_mutations_count_too():
    c = new_customer()
    emails = [f"frag-{uuid.uuid4().hex[:12]}-{i}@example.com" for i in range(4)]
    spread = "mutation { ...A ...B } fragment A on Mutation { %s } fragment B on Mutation { %s }" % (
        _registers(emails[:3]), _registers(emails[3:]).replace("a0:", "b0:") + " b1: " + _registers(emails[:1])[4:]
        + " b2: " + _registers(emails[1:2])[4:])  # 3 + 3 = 6 root fields through two fragments
    assert code_of(post(spread)) == "TOO_MANY_MUTATIONS"
    assert not any(_exists(e) for e in emails)
    cancels = " ".join(f'c{i}: cancelReservation(confirmationCode: "SQ-NOPE{i:02d}") {{ id }}' for i in range(6))
    assert code_of(post("mutation { %s }" % cancels, token=c["token"])) == "TOO_MANY_MUTATIONS"


def test_queries_are_not_limited_by_the_mutation_rule():
    fields = " ".join(f"q{i}: vehicles {{ id }}" for i in range(12))
    body = post("{ %s }" % fields).json()
    assert "errors" not in body and len(body["data"]) == 12
