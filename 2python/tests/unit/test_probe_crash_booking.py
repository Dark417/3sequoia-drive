"""The crash probe (P7-F7-T1) must be able to fail: its pure function on made-up rows."""
from test_probe_p6 import load

problems = load("crash_booking").problems


def reservation(status: str, **more) -> dict:
    return {"id": "r", "status": status, "hold_key": None, "authorization_key": "r:auth:1", "final_total_cents": None, "payment_pending": 0, "move_pending": 0, **more}


def entry(kind: str, cents: int = 100, key: str = "r:auth:1", owner: str = "r") -> dict:
    return {"kind": kind, "reservation_id": owner, "amount_cents": cents, "entry_key": key if kind == "AUTHORIZE" else f"{key}:{kind}",
            "authorization_key": None if kind == "AUTHORIZE" else key}


OPEN = entry("AUTHORIZE")


def test_what_fits():
    assert problems([reservation("CONFIRMED")], ["r"], [OPEN]) == []
    assert problems([reservation("ACTIVE", hold_key="r#2")], ["r#2"], [OPEN]) == []
    assert problems([reservation("CANCELLED")], [], [OPEN, entry("VOID")]) == []
    assert problems([reservation("COMPLETED", final_total_cents=130)], [], [OPEN, entry("CAPTURE"), entry("CHARGE", 30)]) == []


def test_what_does_not():
    for rows, holds, ledger, text in (
            ([reservation("CONFIRMED")], [], [OPEN], "with the holds []"), ([reservation("CONFIRMED")], ["r", "r#2"], [OPEN], "with the holds"),
            ([reservation("CONFIRMED")], ["r"], [], "open authorizations []"), ([reservation("CANCELLED")], ["r"], [OPEN, entry("VOID")], "with the holds"),
            ([reservation("CANCELLED")], [], [OPEN], "open authorizations ['r:auth:1']"), ([reservation("CANCELLED")], [], [OPEN, entry("CAPTURE")], "100 was taken"),
            ([reservation("COMPLETED", final_total_cents=130)], [], [OPEN, entry("CAPTURE")], "100 was taken"),
            ([reservation("COMPLETED", final_total_cents=100, payment_pending=1)], [], [OPEN, entry("CAPTURE")], "still waits"),
            ([], ["x#1"], [], "hold x#1 of no reservation"), ([], [], [entry("AUTHORIZE", key="x:auth:1", owner="x")], "x:auth:1 of no reservation")):
        found = problems(rows, holds, ledger)
        assert len(found) == 1 and text in found[0], (found, text)
