"""Kill booking-service in the middle of a booking, a change of dates, a cancel and a return: after the clean-up nothing is left over, and
every payment fits its reservation (P7-F7-T1).

    python scripts/probes/crash_booking.py [--rounds 40]        (STACK=python|java, default python)

Starts its own stack on empty SQLite files (dev.start_stack), so it refuses SEQUOIA_REUSE=1. Every round sends one request and kills the
process at a random moment while it runs, then starts it again. At the end everything in fleet and payment is made an hour older and
booking's jobs run: java's own (with a short interval), python's functions called from here. Then it reads the three databases: a live
reservation has its one hold and its one open authorization; one that has ended has none, and was charged exactly finalTotalCents, or
nothing when it was cancelled; no hold and no open authorization belongs to nobody. Exit 1 otherwise, and also when no kill ever
left anything behind: then the probe has shown nothing.
"""
import argparse
import asyncio
import os
import pathlib
import random
import sqlite3
import statistics
import sys
import threading
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone

import httpx

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import verify  # noqa: E402

import invariants  # noqa: E402

JAVA = os.environ.get("STACK", "python") == "java"
LIVE = ("CONFIRMED", "ACTIVE")
CLEAN_UP_SECONDS = 60
LOGIN = "mutation($e: String!, $p: String!) { login(email: $e, password: $p) { token } }"
CREATE = "mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { confirmationCode } }"
CHANGE = "mutation($c: String!, $p: DateTime!, $r: DateTime!) { changeReservationDates(confirmationCode: $c, pickupAt: $p, returnAt: $r) { id } }"
CANCEL = "mutation($c: String!) { cancelReservation(confirmationCode: $c) { id } }"
PICK_UP = "mutation($c: String!) { pickUp(confirmationCode: $c, odometer: 1, fuel: 8) { id } }"
RETURN = "mutation($c: String!) { returnVehicle(confirmationCode: $c, odometer: 2, fuel: 8) { id } }"
OPERATIONS = ("create", "change", "cancel", "return")


def problems(reservations: list[dict], holds: list[str], ledger: list[dict]) -> list[str]:
    """Pure: everything that does not fit. `holds`: the keys of the reservation holds. `ledger`: rows of payment's ledger_entries."""
    out = []
    ended = {e["authorization_key"] for e in ledger if e["kind"] in ("CAPTURE", "VOID")}
    open_keys = {e["entry_key"]: e["reservation_id"] for e in ledger if e["kind"] == "AUTHORIZE" and e["entry_key"] not in ended}
    for r in reservations:
        live = r["status"] in LIVE
        mine = [h for h in holds if h.partition("#")[0] == r["id"]]
        if mine != ([r["hold_key"] or r["id"]] if live else []):
            out.append(f"{r['id']} is {r['status']} with the holds {mine}")
        keys = [k for k, owner in open_keys.items() if owner == r["id"]]
        if keys != ([r["authorization_key"]] if live else []):
            out.append(f"{r['id']} is {r['status']} with the open authorizations {keys}")
        taken = sum(e["amount_cents"] for e in ledger if e["reservation_id"] == r["id"] and e["kind"] in ("CAPTURE", "CHARGE"))
        if taken != (r["final_total_cents"] if r["status"] == "COMPLETED" else 0):
            out.append(f"{r['id']} is {r['status']}, final total {r['final_total_cents']}, but {taken} was taken")
        if r["payment_pending"] or r["move_pending"]:
            out.append(f"{r['id']} still waits for payment or fleet")
    known = {r["id"] for r in reservations}
    out += [f"hold {h} of no reservation" for h in holds if h.partition("#")[0] not in known]
    out += [f"open authorization {k} of no reservation" for k, owner in open_keys.items() if owner not in known]
    return out


def _file(variable: str) -> str:
    return os.environ[variable].removeprefix("sqlite+aiosqlite:///").removeprefix("jdbc:sqlite:")


def _rows(variable: str, query: str) -> list[dict]:
    with closing(sqlite3.connect(f"file:{_file(variable)}?mode=ro", uri=True, timeout=10)) as db:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute(query)]


def stored() -> tuple[list[dict], list[str], list[dict]]:
    return (_rows("BOOKING_DB_URL", "SELECT * FROM reservations"),
            [r["reservation_id"] for r in _rows("FLEET_DB_URL", "SELECT reservation_id FROM vehicle_holds WHERE kind = 'RESERVATION'")],
            _rows("PAYMENT_DB_URL", "SELECT * FROM ledger_entries ORDER BY id"))


def an_hour_older() -> None:
    """The clean-up leaves alone what is younger than ten minutes: a booking may still be on its way."""
    for variable, table in (("FLEET_DB_URL", "vehicle_holds"), ("PAYMENT_DB_URL", "ledger_entries")):
        with closing(sqlite3.connect(_file(variable), timeout=10)) as db, db:
            db.execute(f"UPDATE {table} SET created_at = strftime('%Y-%m-%d %H:%M:%S.000000', created_at, '-1 hour')")


async def python_jobs() -> None:
    """What booking's jobs do every minute and every hour."""
    import grpc

    from booking_service import orphans, pending
    from booking_service.db import make_engine, make_session_factory
    from booking_service.fleet_client import FleetClient
    from booking_service.payment_client import PaymentClient

    engine = make_engine()
    sessions, now = make_session_factory(engine), datetime.now(timezone.utc)
    async with grpc.aio.insecure_channel("localhost:50063") as fleet_channel, grpc.aio.insecure_channel("localhost:50065") as payment_channel:
        fleet, payments = FleetClient(fleet_channel), PaymentClient(payment_channel)
        await pending.settle_all(sessions, fleet, payments)
        await orphans.release_orphans(sessions, fleet, now)
        await orphans.void_orphans(sessions, payments, now)
    await engine.dispose()


def clean_up(stack) -> None:
    an_hour_older()
    if not JAVA:
        asyncio.run(python_jobs())
        return
    stack.stop("booking-service")
    stack.start("booking-service", {"ORPHANS_EVERYSECONDS": "1", "PENDING_EVERYSECONDS": "1"})
    until = time.monotonic() + CLEAN_UP_SECONDS
    while problems(*stored()) and time.monotonic() < until:
        time.sleep(1)


def kill(stack, env: dict | None = None) -> None:
    """No goodbye: what a power cut or an out-of-memory kill does."""
    process, _ = stack._running["booking-service"]
    process.kill()
    process.wait(10)
    stack.stop("booking-service")  # removes its log
    stack.start("booking-service", env)


def left_behind() -> int:
    """The hold of a returned rental does not count: it always stays until the hourly clean-up."""
    return sum(" is COMPLETED with the holds " not in p for p in problems(*stored()))


def run(stack, rounds: int, staff_email: str) -> dict[str, int]:
    """Returns how often a kill left something behind, by operation."""
    me = invariants.register_account()
    staff = invariants.gql(LOGIN, {"e": staff_email, "p": verify.STAFF_PASSWORD})["login"]["token"]
    first = datetime(2035, 1, 1, tzinfo=timezone.utc)
    windows = iter(range(10**6))

    def window() -> dict:
        start = first + next(windows) * timedelta(days=10)
        return {"p": invariants.z(start), "r": invariants.z(start + timedelta(days=2))}

    def book() -> str:
        return invariants.gql(CREATE, {"v": "1", **window()}, me)["createReservation"]["confirmationCode"]

    def request(operation: str) -> tuple[str, dict, str]:
        """What to send, with everything it needs done before."""
        if operation == "create":
            return CREATE, {"v": "1", **window()}, me
        code = book()
        if operation == "change":
            return CHANGE, {"c": code, **window()}, me
        if operation == "cancel":
            return CANCEL, {"c": code}, me
        invariants.gql(PICK_UP, {"c": code}, staff)
        return RETURN, {"c": code}, staff

    usual = {}
    for operation in OPERATIONS:  # how long each one takes, so that the kill comes while it runs
        times = []
        for _ in range(3):
            stack.stop("booking-service")  # as in a round: a service that has just started is slower, java's by far
            stack.start("booking-service")
            query, variables, who = request(operation)
            began = time.perf_counter()
            invariants.gql(query, variables, who)
            times.append(time.perf_counter() - began)
        usual[operation] = statistics.median(times)
    print("usual milliseconds:", {k: round(v * 1000) for k, v in usual.items()}, flush=True)

    left = dict.fromkeys(OPERATIONS, 0)
    for i in range(rounds):
        operation = OPERATIONS[i % len(OPERATIONS)]
        query, variables, who = request(operation)
        before = left_behind()

        def send() -> None:
            try:
                httpx.post(f"{invariants.GATEWAY}/graphql", json={"query": query, "variables": variables}, headers={"Authorization": f"Bearer {who}"}, timeout=30)
            except httpx.HTTPError:
                pass  # the answer does not matter, only what is stored

        sending = threading.Thread(target=send)
        sending.start()
        time.sleep(random.uniform(0.1, 1.1) * usual[operation])
        kill(stack)
        sending.join()
        left[operation] += left_behind() > before
        if operation == "return":  # killed before it was written: Staff click again, or the vehicle is never back for the next round
            httpx.post(f"{invariants.GATEWAY}/graphql", json={"query": query, "variables": variables}, headers={"Authorization": f"Bearer {who}"}, timeout=30)
    return left


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=40)
    rounds = ap.parse_args().rounds
    if os.environ.get("SEQUOIA_REUSE") == "1":
        print("crash_booking.py starts its own stack; unset SEQUOIA_REUSE and stop the running services.")
        return 2
    with verify.fresh_databases(), verify.start_stack(os.environ.get("STACK", "python")) as stack:
        verify.seed_staff(stack)
        left = run(stack, rounds, os.environ["SEED_STAFF_EMAIL"])
        clean_up(stack)
        reservations, holds, ledger = stored()
        wrong = problems(reservations, holds, ledger)
    for p in wrong:
        print(f"PROBLEM {p}")
    print(f"{rounds} kills, something was left behind after {sum(left.values())} ({left}); {len(reservations)} reservations, {len(ledger)} ledger rows; "
          f"{len(wrong)} wrong after the clean-up")
    if not any(left.values()):
        print("no kill left anything behind: the probe has shown nothing")
        return 1
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
