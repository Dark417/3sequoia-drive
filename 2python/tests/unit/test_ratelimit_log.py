import pytest

from sequoia_common.ratelimit import Decision, Policy, Rule, SlidingWindowLog


def test_a_stamp_exactly_window_ms_old_is_outside_one_ms_newer_is_inside():
    log = SlidingWindowLog()
    rules = [Rule(1, 1000)]
    assert log.record_and_allow("k", rules, 5000) == Decision(True, 0)
    assert log.record_and_allow("k", rules, 5999) == Decision(False, 1)
    assert log.record_and_allow("k", rules, 6000) == Decision(True, 0)


def test_retry_after_is_the_latest_of_the_violated_rules():
    log = SlidingWindowLog()
    rules = [Rule(2, 10_000), Rule(1, 1000)]
    assert log.record_and_allow("k", rules, 0).allowed
    assert log.record_and_allow("k", rules, 1000).allowed
    # t=1500: burst frees at 2000, sustained frees at 10000; both must hold.
    assert log.record_and_allow("k", rules, 1500) == Decision(False, 8500)


def test_more_stamps_than_the_limit_waits_for_enough_to_leave():
    log = SlidingWindowLog()
    for t in (0, 100, 200):
        assert log.record_and_allow("k", [Rule(3, 1000)], t).allowed
    # A stricter rule on the same key: 3 inside, limit 1, so all three must leave (the last at t=1200).
    assert log.record_and_allow("k", [Rule(1, 1000)], 300) == Decision(False, 900)


def test_no_rules_allows_and_keeps_nothing():
    log = SlidingWindowLog()
    assert log.record_and_allow("k", [], 0) == Decision(True, 0)
    assert log._logs == {}


def test_a_key_keeps_only_stamps_inside_its_longest_window():
    log = SlidingWindowLog()
    rules = [Rule(100, 1000), Rule(100, 3000)]
    for t in range(0, 5000, 500):
        log.record_and_allow("k", rules, t)
    stamps, longest = log._logs["k"]
    assert longest == 3000
    assert stamps == [2000, 2500, 3000, 3500, 4000, 4500]


def test_idle_keys_are_deleted_once_their_stamps_expire():
    log = SlidingWindowLog()
    for i in range(200):
        log.record_and_allow(f"idle{i}", [Rule(1, 1000)], 0)
    for _ in range(300):
        log.record_and_allow("busy", [Rule(1000, 1000)], 5000)
    assert set(log._logs) == {"busy"}


def test_one_off_keys_are_swept_while_another_key_stays_alive():
    """Review PR #2 finding 3: with a live key and a new key on every call, the sweep threshold was never reached."""
    log = SlidingWindowLog()
    log.record_and_allow("alive", [Rule(10, 60_000)], 0)
    for now in range(1, 5000):  # one call per ms, each with a key never seen again
        log.record_and_allow(f"once-{now}", [Rule(10, 1000)], now)
    assert len(log._logs) < 2500  # only the last second is alive; before the fix all 5000 keys stayed


def test_rules_must_be_positive():
    with pytest.raises(ValueError):
        Rule(0, 1000)
    with pytest.raises(ValueError):
        Rule(1, 0)


def test_policy_gives_a_sustained_and_a_one_second_burst_rule():
    assert Policy("user", 600, 60, 100).rules() == (Rule(600, 60_000), Rule(100, 1000))
