"""The two P6 probes must be able to fail: their pure functions on made-up answers."""
import importlib.util
import pathlib
import sys

PROBES = pathlib.Path(__file__).resolve().parents[3] / "scripts" / "probes"
sys.path.insert(0, str(PROBES))


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, PROBES / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def won(vehicle: str) -> dict:
    return {"data": {"createClassReservation": {"vehicle": {"id": vehicle}}}}


def lost(code: str) -> dict:
    return {"errors": [{"extensions": {"code": code}}]}


def test_concurrent_class():
    problem = load("concurrent_class").problem
    assert problem([won("1"), won("2"), lost("CLASS_UNAVAILABLE")], {"1", "2"}) is None
    assert "booked were ['1', '1']" in problem([won("1"), won("1")], {"1", "2"})
    assert "booked were ['1']" in problem([won("1"), lost("CLASS_UNAVAILABLE")], {"1", "2"})
    assert "DOWNSTREAM" in problem([won("1"), lost("DOWNSTREAM_SERVICE_ERROR")], {"1"})


def test_change_vs_cancel():
    problem = load("change_vs_cancel").problem
    live, gone = {"status": "CONFIRMED", "pickupAt": "a", "returnAt": "b"}, {"status": "CANCELLED", "pickupAt": "a", "returnAt": "b"}
    assert problem(live, [("a", "b")], set()) is None and problem(gone, [], {"CANNOT_CHANGE"}) is None
    for reservation, holds in ((live, []), (live, [("a", "c")]), (live, [("a", "b"), ("a", "b")]), (gone, [("a", "b")])):
        assert "the holds are" in problem(reservation, holds, set())
    assert "unexpected" in problem(gone, [], {None})


def test_change_vs_cancel_without_a_cancel():
    """Review PR #13 round 2, finding 6: a round with three changes passed when all of them were refused."""
    problem = load("change_vs_cancel").problem
    old, new = {"status": "CONFIRMED", "pickupAt": "a", "returnAt": "b"}, {"status": "CONFIRMED", "pickupAt": "c", "returnAt": "d"}
    assert problem(new, [("c", "d")], {"CANNOT_CHANGE"}, must_be=("c", "d"), changed=1) is None
    assert "no change succeeded" in problem(old, [("a", "b")], {"CANNOT_CHANGE"}, must_be=("c", "d"), changed=0)
    assert "instead of" in problem(old, [("a", "b")], set(), must_be=("c", "d"), changed=3)
    assert "instead of" in problem({**new, "status": "CANCELLED"}, [], set(), must_be=("c", "d"), changed=1)
