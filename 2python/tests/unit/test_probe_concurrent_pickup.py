"""The concurrent pick-up probe (P5-F7-T1) must be able to fail: its pure function on made-up answers."""
import pathlib
import sys

PROBES = pathlib.Path(__file__).resolve().parents[3] / "scripts" / "probes"


def test_only_one_winner_whose_reading_was_kept_is_right(monkeypatch):
    monkeypatch.syspath_prepend(str(PROBES))
    from concurrent_pickup import problem

    won = lambda n: {"data": {"pickUp": {"odometerOut": n}}}  # noqa: E731
    lost = lambda code: {"data": None, "errors": [{"message": "x", "extensions": {"code": code}}]}  # noqa: E731
    kept = {"status": "ACTIVE", "odometerOut": 1000}
    assert problem([won(1000), lost("INVALID_TRANSITION")], kept) is None
    assert "2 pick-ups succeeded" in problem([won(1000), won(1001)], kept)
    assert "0 pick-ups succeeded" in problem([lost("INVALID_TRANSITION")] * 2, kept)
    assert "INTERNAL" in problem([won(1000), lost("INTERNAL")], kept)
    assert "the winner wrote 1001" in problem([lost("INVALID_TRANSITION"), won(1001)], kept)
    sys.modules.pop("concurrent_pickup", None)
