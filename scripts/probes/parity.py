"""Parity probe (P4-F5-T1): the same requests to the Python stack and to the Java stack, answers compared.

    python scripts/probes/parity.py

Starts each stack in turn (dev.start_stack, empty SQLite files in a temp folder, no UI needed but started anyway),
sends one fixed scenario through its edge (finding cars, quotes, booking, cancelling, accounts, every error code,
bad requests), and keeps status, content-type, Retry-After and the JSON body of each answer. Values that differ by
nature (user and reservation ids, confirmation codes, createdAt) become placeholders numbered by first appearance,
so a Java id that points at the wrong row still shows. Tokens are opaque (`<token>`): two tokens issued in the same
second may be equal, so their behaviour is checked by the next authenticated request instead. A step whose token is
missing (its register or login failed) is marked not run; the rest is still compared, and the probe fails even if
both stacks skipped the same step. Refuses SEQUOIA_REUSE=1: it
must not write into running services' data. Prints every difference; exit 1 if any is not
in ACCEPTED (each with its reason). The check functions are pure, so unit tests can feed them answers.
"""
import json
import os
import pathlib
import re
import secrets
import sys
import tempfile

import httpx

REPO = pathlib.Path(__file__).resolve().parents[2]
PORT_BASE = {"python": 9080, "java": 8080}
P, R = "2030-06-01T10:00:00Z", "2030-06-04T10:00:00Z"
PASSWORD = "correct horse battery"

# Differences that are allowed, by step name, with the reason. Empty: the stacks answer alike.
ACCEPTED: dict[str, str] = {}

VEHICLE = "id make model year vehicleClass seats transmission dailyRateCents location { id code name city state }"
RES = ("id confirmationCode status pickupAt returnAt days dailyRateCents subtotalCents taxCents totalCents createdAt"
       " vehicle { id make } customer { id }")
AUTH = "token user { id email }"


def gql(query: str, variables: dict | None = None, token: str | None = None) -> dict:
    return {"method": "POST", "path": "/graphql", "json": {"query": query, "variables": variables or {}}, "token": token}


def scenario() -> list[tuple[str, dict]]:
    """(name, request); `token` is a name ("a", "b") resolved from earlier register answers."""
    reg = "mutation($e: String!, $p: String!) { register(email: $e, password: $p) { " + AUTH + " } }"
    login = "mutation($e: String!, $p: String!) { login(email: $e, password: $p) { " + AUTH + " } }"
    quote = ("query($v: ID!, $p: DateTime!, $r: DateTime!) { quote(vehicleId: $v, pickupAt: $p, returnAt: $r)"
             " { days dailyRateCents subtotalCents taxCents totalCents pickupAt returnAt vehicle { id model } } }")
    create = ("mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p,"
              " returnAt: $r) { " + RES + " } }")
    one = "query($c: String!) { reservation(confirmationCode: $c) { " + RES + " } }"
    cancel = "mutation($c: String!) { cancelReservation(confirmationCode: $c) { id status } }"
    vehicles = "query($l: ID, $c: VehicleClass, $p: DateTime, $r: DateTime) { vehicles(locationId: $l, vehicleClass: $c, pickupAt: $p, returnAt: $r) { id } }"
    steps = [
        ("healthz", {"method": "GET", "path": "/healthz"}),
        ("locations", gql("{ locations { id code name city state } }")),
        ("vehicles all", gql("{ vehicles { " + VEHICLE + " } }")),
        ("vehicles by class", gql(vehicles, {"c": "SUV"})),
        ("vehicles by location", gql(vehicles, {"l": "1"})),
        ("vehicles free in a range", gql(vehicles, {"p": P, "r": R})),
        ("vehicles pickup only", gql(vehicles, {"p": P})),
        ("vehicles return before pickup", gql(vehicles, {"p": R, "r": P})),
        ("vehicles no offset", gql(vehicles, {"p": "2030-06-01T10:00:00", "r": R})),
        ("vehicles lowercase z", gql(vehicles, {"p": "2030-06-01T10:00:00z", "r": R})),
        ("vehicles offset 18:01", gql(vehicles, {"p": "2030-06-01T10:00:00+18:01", "r": R})),
        ("vehicles fraction and offset", gql(vehicles, {"p": "2030-06-01T10:00:00.123456789+05:30", "r": R})),
        ("vehicles bad class", gql(vehicles, {"c": "SPACESHIP"})),
        ("vehicle 1", gql("{ vehicle(id: \"1\") { " + VEHICLE + " } }")),
        ("vehicle unknown", gql("{ vehicle(id: \"99999\") { id } }")),
        ("vehicle not canonical", gql("{ vehicle(id: \"01\") { id } }")),
        ("quote", gql(quote, {"v": "1", "p": P, "r": R})),
        ("quote fraction cut", gql(quote, {"v": "1", "p": "2030-06-01T10:00:00.9Z", "r": R})),
        ("quote 25 hours", gql(quote, {"v": "2", "p": P, "r": "2030-06-02T11:00:00Z"})),
        ("quote unknown vehicle", gql(quote, {"v": "99999", "p": P, "r": R})),
        ("quote in the past", gql(quote, {"v": "1", "p": "2020-01-01T00:00:00Z", "r": "2020-01-02T00:00:00Z"})),
        ("quote return before pickup", gql(quote, {"v": "1", "p": R, "r": P})),
        ("quote over 30 days", gql(quote, {"v": "1", "p": P, "r": "2030-07-02T10:00:01Z"})),
        ("register a", gql(reg, {"e": "  Parity.A@Example.COM ", "p": PASSWORD})),
        ("register b", gql(reg, {"e": "parity.b@example.com", "p": PASSWORD})),
        ("register taken", gql(reg, {"e": "PARITY.A@example.com", "p": PASSWORD})),
        ("register invalid email", gql(reg, {"e": "a..b@example.com", "p": "short"})),
        ("register weak password", gql(reg, {"e": "parity.c@example.com", "p": "seven77"})),
        ("register long password", gql(reg, {"e": "parity.c@example.com", "p": "x" * 129})),
        ("login wrong password", gql(login, {"e": "parity.a@example.com", "p": "wrong password"})),
        ("login unknown", gql(login, {"e": "nobody@example.com", "p": PASSWORD})),
        ("login invalid email", gql(login, {"e": "nope", "p": PASSWORD})),
        ("login", gql(login, {"e": "PARITY.A@EXAMPLE.COM", "p": PASSWORD})),
        ("me a", gql("{ me { id email } }", token="a")),
        ("me with the login token", gql("{ me { id email } }", token="login")),
        ("me nobody", gql("{ me { id email } }")),
        ("me bad token", {**gql("{ me { id } }"), "raw_auth": "Bearer not.a.token"}),
        ("me wrong scheme", {**gql("{ me { id } }"), "raw_auth": "Basic abc"}),
        ("reservations nobody", gql("{ reservations { id } }")),
        ("create nobody", gql(create, {"v": "1", "p": P, "r": R})),
        ("create a", gql(create, {"v": "1", "p": P, "r": R}, "a")),
        ("create overlap", gql(create, {"v": "1", "p": "2030-06-03T10:00:00Z", "r": "2030-06-05T10:00:00Z"}, "b")),
        ("create back to back", gql(create, {"v": "1", "p": R, "r": "2030-06-05T10:00:00Z"}, "b")),
        ("create unknown vehicle", gql(create, {"v": "99999", "p": P, "r": R}, "a")),
        ("create in the past", gql(create, {"v": "1", "p": "2020-01-01T00:00:00Z", "r": "2020-01-02T00:00:00Z"}, "a")),
        ("vehicles free after booking", gql(vehicles, {"p": P, "r": R})),
        ("reservations a", gql("{ reservations { " + RES + " } }", token="a")),
        ("reservation a", gql(one, {"c": "@code1"}, "a")),
        ("reservation as b", gql(one, {"c": "@code1"}, "b")),
        ("reservation unknown", gql(one, {"c": "SQ-ZZZZZZ"}, "a")),
        ("cancel as b", gql(cancel, {"c": "@code1"}, "b")),
        ("cancel a", gql(cancel, {"c": "@code1"}, "a")),
        ("cancel again", gql(cancel, {"c": "@code1"}, "a")),
        ("cancel unknown", gql(cancel, {"c": "SQ-ZZZZZZ"}, "a")),
        ("vehicles free after cancel", gql(vehicles, {"p": P, "r": R})),
        ("entities", gql("query($r: [_Any!]!) { _entities(representations: $r) { __typename } }",
                         {"r": [{"__typename": "Vehicle", "id": "1"}]})),
        ("syntax error", gql("{ vehicles { id }")),
        ("unknown field", gql("{ vehicles { colour } }")),
        ("missing variable", gql("query($v: ID!) { vehicle(id: $v) { id } }")),
        ("wrong variable type", gql("query($v: ID!) { vehicle(id: $v) { id } }", {"v": {"x": 1}})),
        ("no query", {"method": "POST", "path": "/graphql", "json": {"variables": {}}}),
        ("body not json", {"method": "POST", "path": "/graphql", "content": b"{not json", "type": "application/json"}),
        ("body is a list", {"method": "POST", "path": "/graphql", "json": [1, 2]}),
        ("text/plain body", {"method": "POST", "path": "/graphql", "content": b'{"query": "{ locations { id } }"}', "type": "text/plain"}),
        ("GET graphql", {"method": "GET", "path": "/graphql?query=%7B%20locations%20%7B%20id%20%7D%20%7D"}),
        ("unknown path", {"method": "GET", "path": "/nope"}),
        ("POST healthz", {"method": "POST", "path": "/healthz"}),
    ]
    steps += [(f"login limit {i + 1}", gql(login, {"e": "parity.b@example.com", "p": "wrong " + str(i)})) for i in range(10)]
    steps.append(("login limit 11 right password", gql(login, {"e": "parity.b@example.com", "p": PASSWORD})))
    return steps


VARIABLE_KEYS = {"confirmationCode": "code", "createdAt": "time"}


def normalize(body, names: dict) -> object:
    """Tokens, confirmation codes, createdAt and the ids of users and reservations become numbered placeholders."""
    def walk(v, parent_key=None, typename=None):
        if isinstance(v, dict):
            kind = v.get("__typename") or typename
            out = {}
            for k, x in v.items():
                if k == "token" and isinstance(x, str):  # opaque: equal or not depends on the second it was issued
                    out[k] = "<token>"
                elif k in VARIABLE_KEYS and isinstance(x, str):
                    # createdAt with its reservation: two created in the same second on one stack only are no difference
                    value = f"{v.get('id')} {x}" if k == "createdAt" else x
                    out[k] = names.setdefault((VARIABLE_KEYS[k], value), f"<{VARIABLE_KEYS[k]}{sum(1 for n in names if n[0] == VARIABLE_KEYS[k]) + 1}>")
                elif k == "id" and isinstance(x, str) and parent_key in ("user", "customer", "me", "createReservation",
                                                                         "reservation", "reservations", "cancelReservation"):
                    kind_name = "user" if parent_key in ("user", "customer", "me") else "res"
                    out[k] = names.setdefault((kind_name, x), f"<{kind_name}{sum(1 for n in names if n[0] == kind_name) + 1}>")
                else:
                    out[k] = walk(x, k if not isinstance(x, list) else k, kind)
            return out
        if isinstance(v, list):
            return [walk(x, parent_key, typename) for x in v]
        return v
    return walk(body)


def answer_of(r: httpx.Response, names: dict) -> dict:
    try:
        body = normalize(r.json(), names)
    except ValueError:
        body = {"<not json>": r.text[:200]}
    text = json.dumps(body)
    for (kind, value), placeholder in names.items():
        if kind == "code":  # also inside messages, e.g. "no reservation 'SQ-...'"
            text = text.replace(value, placeholder)
    body = json.loads(text)
    return {"status": r.status_code, "content-type": (r.headers.get("content-type") or "").split(";")[0].strip(),
            "retry-after": r.headers.get("retry-after"), "body": body}


def run_scenario(base_url: str) -> dict[str, dict]:
    tokens, codes, names, answers = {}, {}, {}, {}
    with httpx.Client(base_url=base_url, timeout=30) as client:
        for name, req in scenario():
            headers = {}
            if req.get("token"):
                if req["token"] not in tokens:  # its register or login failed: that answer is compared already
                    answers[name] = {"not run": f"no token {req['token']}"}
                    continue
                headers["Authorization"] = f"Bearer {tokens[req['token']]}"
            if "@code1" in json.dumps(req.get("json")) and "code1" not in codes:  # create a failed
                answers[name] = {"not run": "no reservation code"}
                continue
            if req.get("raw_auth"):
                headers["Authorization"] = req["raw_auth"]
            kwargs = {"headers": headers}
            if "json" in req:
                payload = json.loads(json.dumps(req["json"]).replace('"@code1"', json.dumps(codes.get("code1"))))
                kwargs["json"] = payload
            elif "content" in req:
                kwargs["content"] = req["content"]
                headers["content-type"] = req["type"]
            r = client.request(req["method"], req["path"], **kwargs)
            try:
                data = (r.json() or {}).get("data") or {}
            except (ValueError, AttributeError):
                data = {}
            for who in ("a", "b"):
                if name == f"register {who}" and data.get("register"):
                    tokens[who] = data["register"]["token"]
            if name == "login" and data.get("login"):
                tokens["login"] = data["login"]["token"]
            if name == "create a" and data.get("createReservation"):
                codes["code1"] = data["createReservation"]["confirmationCode"]
            answers[name] = answer_of(r, names)
    return answers


def differences(python: dict[str, dict], java: dict[str, dict]) -> list[str]:
    """One line per step whose answers differ and is not ACCEPTED."""
    out = []
    for name in python:
        if python[name] != java.get(name) and name not in ACCEPTED:
            out.append(f"{name}:\n    python {json.dumps(python[name], sort_keys=True)}\n    java   {json.dumps(java.get(name), sort_keys=True)}")
    return out


def not_run(python: dict[str, dict], java: dict[str, dict]) -> list[str]:
    """One line per step a stack skipped: an equal failure on both sides compares nothing, so it is not parity."""
    out = []
    for name in python:
        why = {stack: answers.get(name, {}).get("not run") for stack, answers in (("python", python), ("java", java))}
        if any(why.values()):
            out.append(f"{name}: " + ", ".join(f"{stack} {w or 'ran'}" for stack, w in why.items()))
    return out


def collect(stack: str) -> dict[str, dict]:
    sys.path.insert(0, str(REPO / "scripts"))
    import dev

    with tempfile.TemporaryDirectory(prefix="sequoia-parity-", ignore_cleanup_errors=True) as tmp:
        scheme = "jdbc:sqlite:" if stack == "java" else "sqlite+aiosqlite:///"
        folder = pathlib.Path(tmp).as_posix()
        env = {"USER_DB_URL": f"{scheme}{folder}/user.db", "BOOKING_DB_URL": f"{scheme}{folder}/booking.db",
               "FLEET_DB_URL": f"{scheme}{folder}/fleet.db", "STACK": stack}
        saved = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        try:
            with dev.start_stack(stack):
                return run_scenario(f"http://localhost:{PORT_BASE[stack]}")
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


def main() -> int:
    if os.environ.get("SEQUOIA_REUSE") == "1":  # running services: the scenario would write into their data
        print("parity.py starts its own stacks on empty SQLite files; unset SEQUOIA_REUSE and stop the running services.")
        return 2
    os.environ.setdefault("JWT_SECRET", secrets.token_hex(32))
    python = collect("python")
    java = collect("java")
    problems = differences(python, java)
    for p in problems:
        print(f"DIFFERENT {p}")
    skipped = not_run(python, java)
    for s in skipped:
        print(f"NOT RUN {s}")
    for name, why in ACCEPTED.items():
        print(f"accepted difference {name}: {why}")
    print(f"{len(python)} steps, {len(problems)} different, {len(skipped)} not run" + ("" if problems or skipped else ": PARITY OK"))
    return 1 if problems or skipped else 0


if __name__ == "__main__":
    sys.exit(main())
