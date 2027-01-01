"""The parity probe (P4-F5-T1) must be able to fail: its pure functions on made-up answers."""
import importlib.util
import pathlib

PROBES = pathlib.Path(__file__).resolve().parents[3] / "scripts" / "probes"
spec = importlib.util.spec_from_file_location("parity", PROBES / "parity.py")
parity = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parity)


def test_ids_tokens_and_codes_become_placeholders_by_first_appearance():
    names = {}
    a = parity.normalize({"data": {"register": {"token": "t1", "user": {"id": "41", "email": "a@x.io"}}}}, names)
    b = parity.normalize({"data": {"me": {"id": "41"}, "vehicle": {"id": "3"}}}, names)
    c = parity.normalize({"data": {"createReservation": {"id": "uuid-1", "confirmationCode": "SQ-AAAAAA",
                                                         "customer": {"id": "42"}, "vehicle": {"id": "3"}}}}, names)
    assert a == {"data": {"register": {"token": "<token>", "user": {"id": "<user1>", "email": "a@x.io"}}}}
    assert b == {"data": {"me": {"id": "<user1>"}, "vehicle": {"id": "3"}}}  # vehicle ids are compared as they are
    assert c["data"]["createReservation"] == {"id": "<res1>", "confirmationCode": "<code1>", "customer": {"id": "<user2>"},
                                              "vehicle": {"id": "3"}}


def test_a_wrong_owner_shows_as_a_difference():
    py = {"me": {"status": 200, "body": parity.normalize({"data": {"me": {"id": "1"}}}, {})}}
    names = {}
    parity.normalize({"data": {"register": {"user": {"id": "5"}}}}, names)  # java: user 5 registered first
    java = {"me": {"status": 200, "body": parity.normalize({"data": {"me": {"id": "6"}}}, names)}}
    assert parity.differences(py, java)
    assert parity.differences(py, py) == []


def test_tokens_are_opaque_so_one_second_apart_is_no_difference():  # review PR #2 round 3
    same = parity.normalize({"data": {"register": {"token": "t1"}, "login": {"token": "t1"}}}, {})
    apart = parity.normalize({"data": {"register": {"token": "t1"}, "login": {"token": "t2"}}}, {})
    assert same == apart


def test_a_step_without_its_token_is_not_run_and_the_rest_compared(monkeypatch):  # review PR #2 round 3
    class Answer:
        status_code, headers, text = 200, {"content-type": "application/json"}, ""

        def __init__(self, body):
            self.body = body

        def json(self):
            return self.body

    class Client:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def request(self, method, path, **kwargs):
            if kwargs["headers"].get("Authorization", "Bearer not.a.token") != "Bearer not.a.token" and kwargs["headers"]["Authorization"].startswith("Bearer "):
                raise AssertionError("no step may use a token that was never issued")
            return Answer({"errors": [{"message": "x", "extensions": {"code": "INTERNAL"}}]})

    monkeypatch.setattr(parity.httpx, "Client", Client)
    answers = parity.run_scenario("http://x")
    assert answers["me a"] == {"not run": "no token a"}
    assert answers["create a"] == {"not run": "no token a"}
    assert answers["locations"]["status"] == 200  # the other steps were still sent and kept
    assert len(answers) == len(parity.scenario())


def test_reuse_of_running_services_is_refused(monkeypatch):  # review PR #2 round 3
    monkeypatch.setenv("SEQUOIA_REUSE", "1")
    monkeypatch.setattr(parity, "collect", lambda stack: (_ for _ in ()).throw(AssertionError("started a stack")))
    assert parity.main() == 2


def test_the_same_failure_on_both_stacks_is_not_parity(monkeypatch, capsys):  # review PR #2 round 5
    broken = {"register a": {"status": 200, "body": {"errors": [{"extensions": {"code": "INTERNAL"}}]}},
              "me a": {"not run": "no token a"}}
    monkeypatch.delenv("SEQUOIA_REUSE", raising=False)
    monkeypatch.setenv("JWT_SECRET", "x" * 32)
    monkeypatch.setattr(parity, "collect", lambda stack: broken)
    assert parity.differences(broken, broken) == []
    assert parity.main() == 1
    out = capsys.readouterr().out
    assert "NOT RUN me a: python no token a, java no token a" in out and "PARITY OK" not in out


def test_a_step_without_its_reservation_code_is_not_run(monkeypatch):  # review PR #2 round 5
    def handle(request):
        if b"register(" in request.content:
            return parity.httpx.Response(200, json={"data": {"register": {"token": "t"}}})
        return parity.httpx.Response(200, json={"errors": [{"extensions": {"code": "INTERNAL"}}]})

    real = parity.httpx.Client
    monkeypatch.setattr(parity.httpx, "Client", lambda **k: real(transport=parity.httpx.MockTransport(handle), **k))
    answers = parity.run_scenario("http://x")
    assert answers["create a"]["status"] == 200
    assert answers["cancel a"] == {"not run": "no reservation code"}


def test_two_reservations_in_one_second_are_no_difference_but_a_changed_created_at_is():  # seen 2026-12-15
    def answers(first, second, read):
        names = {}
        return [parity.normalize({"data": {"createReservation": {"id": "r1", "createdAt": first}}}, names),
                parity.normalize({"data": {"createReservation": {"id": "r2", "createdAt": second}}}, names),
                parity.normalize({"data": {"reservation": {"id": "r1", "createdAt": read}}}, names)]

    same_second = answers("2030-01-01T00:00:00Z", "2030-01-01T00:00:00Z", "2030-01-01T00:00:00Z")
    assert same_second == answers("2030-01-01T00:00:00Z", "2030-01-01T00:00:01Z", "2030-01-01T00:00:00Z")
    assert same_second != answers("2030-01-01T00:00:00Z", "2030-01-01T00:00:01Z", "2030-01-01T00:00:09Z")


def test_both_stacks_without_a_no_show_is_no_parity(monkeypatch, capsys):  # review PR #12 round 5, finding 6
    def answers(status):
        return {"no-show state": {"status": 200, "body": {"data": {"myReservations": [{"status": status}]}}}}

    monkeypatch.delenv("SEQUOIA_REUSE", raising=False)
    monkeypatch.setattr(parity, "collect", lambda stack: answers("RESERVED"))
    assert parity.main() == 1
    assert "NO NO_SHOW java" in capsys.readouterr().out
    monkeypatch.setattr(parity, "collect", lambda stack: answers("NO_SHOW"))
    assert parity.main() == 0


def test_the_grace_period_of_the_shell_does_not_reach_the_stacks(monkeypatch):
    import contextlib
    import os
    import sys

    monkeypatch.syspath_prepend(str(PROBES.parent))
    import dev
    import verify

    seen = []

    @contextlib.contextmanager
    def start_stack(stack):
        seen.append(os.environ["NO_SHOW_GRACE_HOURS"])
        yield None

    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(dev, "start_stack", start_stack)
    monkeypatch.setattr(verify, "seed_staff", lambda *a: None)
    monkeypatch.setattr(verify, "seed_admin", lambda *a: None)
    monkeypatch.setattr(parity, "run_scenario", lambda *a: {})
    monkeypatch.delenv("DB", raising=False)  # this test also runs inside `DB=postgres verify.py`
    monkeypatch.setenv("NO_SHOW_GRACE_HOURS", "48")
    parity.collect("python")
    assert seen == ["24"]
    assert os.environ["NO_SHOW_GRACE_HOURS"] == "48"
