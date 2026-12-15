"""The failover check and the two P3-6 probes must be able to fail: feed their pure functions bad data."""
import importlib.util
import pathlib

PROBES = pathlib.Path(__file__).resolve().parents[3] / "scripts" / "probes"


def load(name):
    spec = importlib.util.spec_from_file_location(name, PROBES / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


failover, rate_limit, latency = load("failover"), load("rate_limit"), load("latency")
A, B = "http://localhost:9081", "http://localhost:9085"


def test_survivor_good_data_passes():
    assert failover.check_survivor([(200, A)] * 50, A) == []


def test_survivor_reports_a_non_200():
    problems = failover.check_survivor([(200, A)] * 49 + [(502, None)], A)
    assert len(problems) == 1 and "step 2" in problems[0] and "502" in problems[0]


def test_survivor_reports_a_request_served_by_the_stopped_replica():
    problems = failover.check_survivor([(200, A)] * 49 + [(200, B)], A)
    assert len(problems) == 1 and B in problems[0]


def test_a_reused_replica_b_is_refused_before_anything_is_stopped():
    """Review PR #2 finding 6: with SEQUOIA_REUSE=1 replica B may not be ours; stop() then raised KeyError."""
    class Reused:
        def owns(self, name):
            return name != "graphql-gateway-b"

        def stop(self, name):
            raise AssertionError("must not stop a process it did not start")

    problems = failover.check_owned(Reused())
    assert len(problems) == 1 and "SEQUOIA_REUSE" in problems[0]
    assert failover.run(Reused()) == problems

    class Ours(Reused):
        def owns(self, name):
            return True

    assert failover.check_owned(Ours()) == []


def test_recovery_counts_only_a_200_that_arrived_in_time():
    """Review PR #2 finding 8: a 5xx carries X-Upstream too, and an answer after the deadline is too late."""
    assert failover.served_in_time(200, B, late=False) == B
    assert failover.served_in_time(502, B, late=False) is None
    assert failover.served_in_time(200, B, late=True) is None


def test_recovered_needs_both_replicas():
    assert failover.check_recovered({A, B}, [A, B]) == []
    problems = failover.check_recovered({A}, [A, B])
    assert len(problems) == 1 and "step 3" in problems[0] and B in problems[0]


def test_rate_limit_burst_check():
    good = [(200, None, None)] * 120 + [(429, "1", "RATE_LIMITED")] * 280
    assert rate_limit.check_burst(good) == []
    assert rate_limit.check_burst([(200, None, None)] * 400)  # never limited
    assert rate_limit.check_burst([(200, None, None)] * 50 + [(429, "1", "RATE_LIMITED")] * 350)  # limited too early
    assert rate_limit.check_burst(good[:120] + [(429, None, "RATE_LIMITED")])  # no Retry-After
    assert rate_limit.check_burst(good[:120] + [(429, "61", "RATE_LIMITED")])
    assert rate_limit.check_burst(good[:120] + [(429, "1", "NOT_FOUND")])
    assert rate_limit.check_burst(good[:120] + [(500, None, None)])


def test_percentile_is_nearest_rank():
    ms = [float(i) for i in range(1, 201)]
    assert (latency.percentile(ms, 0.50), latency.percentile(ms, 0.95), latency.percentile(ms, 0.99)) == (100.0, 190.0, 198.0)


def test_rate_limit_bystander_check():  # review PR #2 round 2: during the burst, and `me` is the other account
    me = {"data": {"me": {"id": "7"}}}
    assert rate_limit.check_bystander(200, me, "7", True) == []
    assert rate_limit.check_bystander(200, me, "7", False)  # sent after the burst
    assert rate_limit.check_bystander(429, None, "7", True)
    assert rate_limit.check_bystander(200, {"data": {"me": {"id": "8"}}}, "7", True)  # served as someone else
    assert rate_limit.check_bystander(200, {"data": {"me": None}}, "7", True)


def test_rate_limit_bystander_latency_is_checked_on_its_own():  # review PR #2 round 3: judged by send time
    me = {"data": {"me": {"id": "7"}}}
    assert rate_limit.check_bystander(200, me, "7", True, 4.9) == []  # sent during the burst, answered after it
    assert rate_limit.check_bystander(200, me, "7", True, 5.1)  # but not after waiting this long


def test_rate_limit_expected_id_comes_from_register(monkeypatch):  # review PR #2 round 3
    class Answer:
        def json(self):
            return {"data": {"register": {"token": "t", "user": {"id": "41"}}}}

    monkeypatch.setattr(rate_limit.httpx, "post", lambda *a, **k: Answer())
    assert rate_limit.register() == ("t", "41")
