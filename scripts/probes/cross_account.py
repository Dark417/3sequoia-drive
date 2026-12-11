"""Account A books a car; account B, no token and a bad token try to read, list and cancel it.

    python scripts/probes/cross_account.py

Every attempt goes through the gateway and directly to booking-service (STACK=python|java picks the ports).
Exit 0 only when every attempt is refused (null, an empty list, or an error) and A's booking is still CONFIRMED.
"""
import random
import sys
from datetime import datetime, timezone

import httpx

import invariants

BOOKING = f"http://localhost:{int(invariants.GATEWAY.rsplit(':', 1)[1]) + 3}/graphql"  # booking-service: gateway port + 3
URLS = {"gateway": f"{invariants.GATEWAY}/graphql", "booking": BOOKING}
CREATE = "mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { confirmationCode } }"
READ = "query($c: String!) { reservation(confirmationCode: $c) { confirmationCode } }"
LIST = "{ reservations { confirmationCode } }"
CANCEL = "mutation($c: String!) { cancelReservation(confirmationCode: $c) { status } }"
STATUS = "query($c: String!) { reservation(confirmationCode: $c) { status } }"


def call(url: str, query: str, variables: dict, token: str | None) -> dict:
    headers = {"Authorization": f"Bearer {token}"} if token is not None else {}
    return httpx.post(url, json={"query": query, "variables": variables}, headers=headers, timeout=30).json()


def refused(kind: str, body: dict, code: str) -> bool:
    """Read: null data or an error. List: no row with A's code. Cancel: an error and no data."""
    if kind == "list":
        rows = (body.get("data") or {}).get("reservations") or []
        return all(r["confirmationCode"] != code for r in rows)
    data = body.get("data") or {}
    if kind == "read":
        return data.get("reservation") is None
    return not data.get("cancelReservation")


def main() -> int:
    token_a, token_b = invariants.register_account(), invariants.register_account()
    start = datetime(2035, 1, 1, tzinfo=timezone.utc) + random.randrange(50 * 365 * 24) * invariants.HOUR
    vehicle = invariants.list_vehicles()[0]["id"]
    body = call(URLS["gateway"], CREATE, {"v": vehicle, "p": invariants.z(start), "r": invariants.z(start + 2 * invariants.DAY)}, token_a)
    code = ((body.get("data") or {}).get("createReservation") or {}).get("confirmationCode")
    if not code:
        print(f"PROBLEM: account A could not book: {body}")
        return 1
    print(f"account A booked {code} (vehicle {vehicle})")
    failures = 0
    for who, token in (("account B", token_b), ("no token", None), ("bad token", "not.a.token")):
        for where, url in URLS.items():
            for kind, query in (("read", READ), ("list", LIST), ("cancel", CANCEL)):
                body = call(url, query, {"c": code} if kind != "list" else {}, token)
                ok = refused(kind, body, code)
                failures += not ok
                err = ((body.get("errors") or [{}])[0].get("extensions") or {}).get("code") or ("error" if body.get("errors") else "none")
                print(f"{'refused ' if ok else 'ALLOWED '} {who:10} {where:8} {kind:6} (error: {err})")
    still = (call(URLS["gateway"], STATUS, {"c": code}, token_a).get("data") or {}).get("reservation") or {}
    if still.get("status") != "CONFIRMED":
        failures += 1
        print(f"PROBLEM: account A's booking is {still.get('status')}, expected CONFIRMED")
    print(f"cross_account: {'FAIL, %d problem(s)' % failures if failures else 'OK (every attempt refused)'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
