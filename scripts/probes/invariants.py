"""Check Design Doc 6.2 invariants I1 to I7 against a running stack, over HTTP only.

    python scripts/probes/invariants.py        (STACK=python|java, default python)

Prints every violation and exits 1; prints OK and exits 0 when there are none.
The check_* functions are pure (data in, list of messages out) so unit tests can feed them bad data.
"""
import math
import os
import random
import sys
import uuid
from datetime import datetime, timedelta, timezone

import httpx

DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
GATEWAY = "http://localhost:%d" % ({"python": 9080, "java": 8080}[os.environ.get("STACK", "python")] + 1)
MAX_WINDOWS = 10  # date filters tried for I2
MAX_CANCELLED = 200  # cancelled reservations looked up for I5

RESERVATIONS = """{ reservations { id confirmationCode status pickupAt returnAt days dailyRateCents
  subtotalCents taxCents totalCents vehicle { id } } }"""
VEHICLES = """query($l: ID, $c: VehicleClass, $p: DateTime, $r: DateTime) {
  vehicles(locationId: $l, vehicleClass: $c, pickupAt: $p, returnAt: $r) { id vehicleClass location { id } } }"""


ACCOUNTS = 3  # probe accounts registered by run()
RESERVATION = "query($c: String!) { reservation(confirmationCode: $c) { confirmationCode } }"
_default_token: str | None = None


def register_account() -> str:
    """Registers a fresh probe account and returns its token."""
    m = "mutation($e: String!) { register(email: $e, password: \"probe password\") { token } }"
    r = httpx.post(f"{GATEWAY}/graphql", json={"query": m, "variables": {"e": f"probe-{uuid.uuid4().hex[:12]}@example.com"}}, timeout=30)
    return r.json()["data"]["register"]["token"]


def sign_in() -> str:
    """One shared probe account per process, for callers that need just one customer."""
    global _default_token
    if _default_token is None:
        _default_token = register_account()
    return _default_token


def gql(query: str, variables: dict | None = None, token: str | None = None) -> dict:
    r = httpx.post(f"{GATEWAY}/graphql", json={"query": query, "variables": variables or {}},
                   headers={"Authorization": f"Bearer {token or sign_in()}"}, timeout=30)
    body = r.json()
    if body.get("errors"):
        raise RuntimeError(f"GraphQL error: {body['errors']}")
    return body["data"]


def t(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def z(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def confirmed(reservations: list[dict]) -> list[dict]:
    return [r for r in reservations if r["status"] == "CONFIRMED"]


def overlap(a: dict, b: dict) -> bool:
    return t(a["pickupAt"]) < t(b["returnAt"]) and t(b["pickupAt"]) < t(a["returnAt"])


def check_i1(vehicles: list[dict], locations: list[dict]) -> list[str]:
    """Every Vehicle.location is one of `locations`."""
    known = {loc["id"] for loc in locations}
    return [f"I1: vehicle {v['id']} has location {v['location']['id']}, not in locations {sorted(known)}"
            for v in vehicles if v["location"]["id"] not in known]


def check_i2(all_vehicles: list[dict], filtered: list[dict], flt: dict, reservations: list[dict]) -> list[str]:
    """A filtered result is a subset of the unfiltered one and every row matches the filter."""
    out, label = [], str(flt)
    all_ids = {v["id"] for v in all_vehicles}
    for v in filtered:
        if v["id"] not in all_ids:
            out.append(f"I2: filter {label} returned vehicle {v['id']} that the unfiltered list lacks")
        if flt.get("locationId") and v["location"]["id"] != flt["locationId"]:
            out.append(f"I2: filter {label} returned vehicle {v['id']} at location {v['location']['id']}")
        if flt.get("vehicleClass") and v["vehicleClass"] != flt["vehicleClass"]:
            out.append(f"I2: filter {label} returned vehicle {v['id']} of class {v['vehicleClass']}")
        if flt.get("pickupAt"):
            want = {"pickupAt": flt["pickupAt"], "returnAt": flt["returnAt"]}
            for r in confirmed(reservations):
                if r["vehicle"]["id"] == v["id"] and overlap(r, want):
                    out.append(f"I2: filter {label} returned vehicle {v['id']} but {r['confirmationCode']} overlaps it")
    return out


def check_i3(reservations: list[dict]) -> list[str]:
    """Two CONFIRMED reservations of one vehicle never overlap (half-open ranges)."""
    by_vehicle: dict[str, list[dict]] = {}
    for r in confirmed(reservations):
        by_vehicle.setdefault(r["vehicle"]["id"], []).append(r)
    out = []
    for vid, rs in by_vehicle.items():
        rs.sort(key=lambda r: t(r["pickupAt"]))
        for i, a in enumerate(rs):
            for b in rs[i + 1:]:
                if t(b["pickupAt"]) >= t(a["returnAt"]):
                    break
                out.append(f"I3: vehicle {vid}: {a['confirmationCode']} [{a['pickupAt']}, {a['returnAt']}) overlaps "
                           f"{b['confirmationCode']} [{b['pickupAt']}, {b['returnAt']})")
    return out


def expected_price(rate: int, start: datetime, end: datetime) -> dict:
    days = max(1, math.ceil((end - start) / DAY))
    subtotal = days * rate
    tax = (subtotal * 825 + 5000) // 10000
    return {"days": days, "subtotalCents": subtotal, "taxCents": tax, "totalCents": subtotal + tax}


def check_i4(reservations: list[dict]) -> list[str]:
    """Every reservation's price equals the formula applied to its own rate and times."""
    out = []
    for r in reservations:
        want = expected_price(r["dailyRateCents"], t(r["pickupAt"]), t(r["returnAt"]))
        bad = {k: (r[k], v) for k, v in want.items() if r[k] != v}
        if bad:
            out.append(f"I4: {r['confirmationCode']} (got, expected): {bad}")
    return out


def check_i5(reservations: list[dict], available, everyone: list[dict] | None = None) -> list[str]:
    """A cancelled reservation's vehicle is available for its time, unless a CONFIRMED one holds it.

    `available(pickupAt, returnAt)` returns the set of vehicle ids the API lists for that window.
    `everyone` is every account's reservations (a booking of another account can hold the vehicle too).
    """
    out, live = [], confirmed(everyone if everyone is not None else reservations)
    for r in [x for x in reservations if x["status"] == "CANCELLED"][:MAX_CANCELLED]:
        vid = r["vehicle"]["id"]
        if any(o["vehicle"]["id"] == vid and overlap(o, r) for o in live):
            continue
        if vid not in available(r["pickupAt"], r["returnAt"]):
            out.append(f"I5: {r['confirmationCode']} is CANCELLED but vehicle {vid} is not available for "
                       f"[{r['pickupAt']}, {r['returnAt']})")
    return out


def check_i6(by_account: dict[str, list[dict]]) -> list[str]:
    """No confirmation code appears in two accounts' reservations."""
    owner: dict[str, str] = {}
    out = []
    for account, rs in by_account.items():
        for r in rs:
            code = r["confirmationCode"]
            if code in owner and owner[code] != account:
                out.append(f"I6: {code} is listed for both {owner[code]} and {account}")
            owner.setdefault(code, account)
    return out


def check_i7(by_account: dict[str, list[dict]], lookup) -> list[str]:
    """`lookup(account, code)` is the `reservation` answer; for another account's code it must be None."""
    out = []
    for account in by_account:
        for other, rs in by_account.items():
            if other == account:
                continue
            for r in rs:
                if lookup(account, r["confirmationCode"]) is not None:
                    out.append(f"I7: {account} can read {r['confirmationCode']} of {other}")
    return out


def list_vehicles(**flt) -> list[dict]:
    variables = {"l": flt.get("locationId"), "c": flt.get("vehicleClass"), "p": flt.get("pickupAt"), "r": flt.get("returnAt")}
    return gql(VEHICLES, variables)["vehicles"]


def run() -> list[str]:
    tokens = {f"account{i + 1}": register_account() for i in range(ACCOUNTS)}
    locations = gql("{ locations { id } }")["locations"]
    by_account = {name: gql(RESERVATIONS, token=tok)["reservations"] for name, tok in tokens.items()}
    # Probe accounts are new, so also look through the shared default account the other probes book with.
    by_account["default"] = gql(RESERVATIONS)["reservations"]
    tokens["default"] = sign_in()
    reservations = [r for rs in by_account.values() for r in rs]
    everything = list_vehicles()
    problems = check_i1(everything, locations)

    filters: list[dict] = [{"locationId": loc["id"]} for loc in locations]
    filters += [{"vehicleClass": c} for c in sorted({v["vehicleClass"] for v in everything})]
    for r in random.sample(reservations, min(MAX_WINDOWS, len(reservations))):
        filters.append({"pickupAt": r["pickupAt"], "returnAt": r["returnAt"]})
    start = datetime(2035, 1, 1, tzinfo=timezone.utc) + random.randrange(50 * 365 * 24) * HOUR
    filters.append({"pickupAt": z(start), "returnAt": z(start + 2 * DAY)})
    for flt in filters:
        problems += check_i2(everything, list_vehicles(**flt), flt, reservations)

    problems += check_i3(reservations)  # across accounts: one vehicle, one pool of CONFIRMED bookings
    available = lambda p, r: {v["id"] for v in list_vehicles(pickupAt=p, returnAt=r)}  # noqa: E731
    for rs in by_account.values():
        problems += check_i4(rs) + check_i5(rs, available, reservations)
    problems += check_i6(by_account)
    problems += check_i7(by_account, lambda acc, code: gql(RESERVATION, {"c": code}, tokens[acc])["reservation"])
    return problems


def main() -> int:
    problems = run()
    for p in problems:
        print("VIOLATION", p)
    print(f"invariants: {'FAIL, %d violation(s)' % len(problems) if problems else 'OK (I1 to I7)'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
