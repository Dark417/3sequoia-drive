"""The forged X-Forwarded-For check (review PR #2, finding 2) must be able to fail: feed its pure functions bad data."""
import importlib.util
import pathlib

PATH = pathlib.Path(__file__).resolve().parents[3] / "scripts" / "probes" / "xff_spoof.py"
spec = importlib.util.spec_from_file_location("xff_spoof", PATH)
xff_spoof = importlib.util.module_from_spec(spec)
spec.loader.exec_module(xff_spoof)


def test_limited_good_data_passes():
    assert xff_spoof.check_limited([200] * 5 + [429]) == []
    assert xff_spoof.check_limited([429] * 6) == []  # earlier anonymous traffic already used the budget


def test_limited_reports_a_limit_that_never_hits():
    problems = xff_spoof.check_limited([200] * 6)
    assert len(problems) == 1 and "step 2" in problems[0]


def test_limited_reports_other_statuses_and_a_200_after_a_429():
    assert xff_spoof.check_limited([200] * 4 + [502, 429])
    assert xff_spoof.check_limited([200, 429, 200, 429, 429, 429])


def test_spoofed_all_refused_passes():
    assert xff_spoof.check_spoofed([("X-Forwarded-For: 203.0.113.1", 429)] * 21) == []


def test_spoofed_reports_a_forged_header_that_got_through():
    problems = xff_spoof.check_spoofed([("X-Forwarded-For: 203.0.113.1", 429), ("X-Forwarded-For: 203.0.113.2", 200)])
    assert len(problems) == 1 and "step 3" in problems[0] and "203.0.113.2" in problems[0] and "1 of 2" in problems[0]
