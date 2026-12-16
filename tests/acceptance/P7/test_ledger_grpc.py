"""P7 exit criteria, the ledger (contracts/proto/payment/v1/payment.proto): idempotency and the rules of one authorization.
Straight to payment-service's gRPC port, because no GraphQL operation lets a client repeat a key.
"""
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import grpc
import pytest

from sequoia_proto.payment.v1 import payment_pb2 as pb
from sequoia_proto.payment.v1 import payment_pb2_grpc

TARGET = os.environ.get("PAYMENT_GRPC_TARGET") or {"python": "localhost:50065", "java": "localhost:50055"}[os.environ.get("STACK", "python")]
OK, DECLINED, TIMEOUT = pb.TEST_APPROVED, pb.TEST_DECLINED, pb.TEST_TIMEOUT


@pytest.fixture(scope="module")
def bank():
    with grpc.insecure_channel(TARGET) as channel:
        yield payment_pb2_grpc.PaymentServiceStub(channel)


@pytest.fixture
def rid() -> str:
    return f"test-{uuid.uuid4()}"


def authorize(bank, rid: str, key: str, cents: int = 10000, card=OK, timeout: float = 10):
    return bank.Authorize(pb.AuthorizeRequest(idempotency_key=key, reservation_id=rid, amount_cents=cents, card=card), timeout=timeout)


def capture(bank, rid: str, key: str, auth: str, cents: int):
    r = bank.Capture(pb.CaptureRequest(idempotency_key=key, reservation_id=rid, authorization_key=auth, amount_cents=cents), timeout=10)
    return r.captured_cents, r.charged_cents


def void(bank, rid: str, auth: str) -> None:
    bank.Void(pb.VoidRequest(authorization_key=auth, reservation_id=rid), timeout=10)


def ledger(bank, rid: str) -> list[tuple[str, str, int]]:
    rows = bank.ListEntries(pb.ListEntriesRequest(reservation_id=rid), timeout=10).entries
    return [(r.key, pb.EntryKind.Name(r.kind), r.amount_cents) for r in rows]


def refused(call, *args, **more) -> str:
    with pytest.raises(grpc.RpcError) as e:
        call(*args, **more)
    return e.value.code().name


def test_one_key_twenty_times_at_once_is_one_row(bank, rid):
    key = f"{rid}:auth:1"
    with ThreadPoolExecutor(20) as pool:
        answers = list(pool.map(lambda _: authorize(bank, rid, key).approved, range(20)))
    assert answers == [True] * 20
    assert ledger(bank, rid) == [(key, "AUTHORIZE", 10000)]
    with ThreadPoolExecutor(20) as pool:
        taken = list(pool.map(lambda _: capture(bank, rid, f"{rid}:capture", key, 12500), range(20)))
    assert taken == [(10000, 2500)] * 20
    expected = [(key, "AUTHORIZE", 10000), (f"{rid}:capture", "CAPTURE", 10000), (f"{rid}:capture:charge", "CHARGE", 2500)]
    assert ledger(bank, rid) == expected
    assert authorize(bank, rid, key).approved and ledger(bank, rid) == expected, "the first answer, also after the capture"


def test_a_key_is_for_one_request_only(bank, rid):
    key = f"{rid}:auth:1"
    authorize(bank, rid, key)
    assert refused(authorize, bank, rid, key, 9999) == "ALREADY_EXISTS"
    assert refused(authorize, bank, f"{rid}-other", key) == "ALREADY_EXISTS"
    capture(bank, rid, f"{rid}:capture", key, 10000)
    assert refused(capture, bank, rid, f"{rid}:capture", key, 10001) == "ALREADY_EXISTS"
    assert ledger(bank, rid) == [(key, "AUTHORIZE", 10000), (f"{rid}:capture", "CAPTURE", 10000)]


def test_a_declined_card_writes_nothing(bank, rid):
    for _ in range(2):
        assert authorize(bank, rid, f"{rid}:auth:1", card=DECLINED).approved is False
    assert ledger(bank, rid) == []


def test_an_authorization_ends_once(bank, rid):
    one, two = f"{rid}:auth:1", f"{rid}:auth:2"
    authorize(bank, rid, one)
    authorize(bank, rid, two, 300)
    for _ in range(2):
        void(bank, rid, one)
    assert refused(capture, bank, rid, f"{rid}:capture", one, 10000) == "FAILED_PRECONDITION"
    assert refused(authorize, bank, rid, f"{rid}:auth:3", 0) == "INVALID_ARGUMENT"
    assert capture(bank, rid, f"{rid}:capture", two, 200) == (200, 0)
    assert refused(void, bank, rid, two) == "FAILED_PRECONDITION"
    assert refused(capture, bank, rid, f"{rid}:again", two, 200) == "FAILED_PRECONDITION"
    assert ledger(bank, rid) == [(one, "AUTHORIZE", 10000), (two, "AUTHORIZE", 300), (f"{one}:void", "VOID", 10000), (f"{rid}:capture", "CAPTURE", 200)]


def test_capture_and_void_at_the_same_time_one_wins(bank):
    for _ in range(10):
        rid = f"test-{uuid.uuid4()}"
        authorize(bank, rid, f"{rid}:auth:1")
        with ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(capture, bank, rid, f"{rid}:capture", f"{rid}:auth:1", 10000), pool.submit(void, bank, rid, f"{rid}:auth:1")]
            failed = [j.exception().code().name for j in jobs if j.exception()]
        assert failed == ["FAILED_PRECONDITION"]
        assert len(ledger(bank, rid)) == 2


def test_a_void_that_comes_first_closes_the_key(bank, rid):
    key = f"{rid}:auth:1"
    void(bank, rid, key)
    assert refused(authorize, bank, rid, key) == "FAILED_PRECONDITION"
    void(bank, rid, key)
    assert ledger(bank, rid) == []


def test_the_timeout_card(bank, rid):
    """What booking does: it stops waiting, voids the key, and nothing is reserved, however late the bank comes."""
    key = f"{rid}:auth:1"
    late: list = []
    waiting = threading.Thread(target=lambda: late.append(_outcome(bank, rid, key)))
    began = time.monotonic()
    waiting.start()
    assert refused(authorize, bank, rid, f"{rid}:auth:2", card=TIMEOUT, timeout=1) == "DEADLINE_EXCEEDED"
    for k in (key, f"{rid}:auth:2"):
        void(bank, rid, k)
    waiting.join(20)
    assert time.monotonic() - began >= 9 and len(late) == 1
    rows = ledger(bank, rid)
    assert sum(cents if kind == "AUTHORIZE" else -cents for _, kind, cents in rows) == 0, rows
    assert late[0] in ("OK", "FAILED_PRECONDITION")


def _outcome(bank, rid: str, key: str) -> str:
    try:
        authorize(bank, rid, key, card=TIMEOUT, timeout=19)
        return "OK"
    except grpc.RpcError as e:
        return e.code().name


def test_a_reservation_from_before_p7_is_charged(bank, rid):
    for _ in range(2):
        assert capture(bank, rid, f"{rid}:capture", "", 8000) == (0, 8000)
    assert ledger(bank, rid) == [(f"{rid}:capture:charge", "CHARGE", 8000)]
    assert refused(capture, bank, rid, f"{rid}:capture", "", 8001) == "ALREADY_EXISTS"


def test_what_is_malformed_or_unknown(bank, rid):
    key = f"{rid}:auth:1"
    for bad in ((rid, "", 100, OK), ("", key, 100, OK), (rid, key, 0, OK), (rid, key, -5, OK), (rid, key, 100, 0), (rid, "x" * 201, 100, OK)):
        assert refused(authorize, bank, *bad) == "INVALID_ARGUMENT", bad
    assert refused(capture, bank, rid, "", key, 100) == refused(capture, bank, rid, f"{rid}:capture", key, 0) == "INVALID_ARGUMENT"
    assert refused(capture, bank, rid, f"{rid}:capture", key, 100) == "NOT_FOUND"
    authorize(bank, rid, key)
    assert refused(capture, bank, f"{rid}-other", f"{rid}:capture", key, 100) == "NOT_FOUND"
    assert refused(void, bank, rid, "") == refused(void, bank, "", key) == "INVALID_ARGUMENT"
    assert ledger(bank, rid) == [(key, "AUTHORIZE", 10000)]


def open_keys(bank, before: str) -> list[str]:
    keys, page = [], ""
    while True:
        r = bank.ListOpenAuthorizations(pb.ListOpenAuthorizationsRequest(created_before=before, page_token=page), timeout=10)
        keys += [a.authorization_key for a in r.authorizations]
        page = r.next_page_token
        if not page:
            return keys


def test_open_authorizations_are_listed_for_the_clean_up(bank, rid):
    left, voided, captured = (f"{rid}:auth:{n}" for n in (1, 2, 3))
    for key in (left, voided, captured):
        authorize(bank, rid, key)
    void(bank, rid, voided)
    capture(bank, rid, f"{rid}:capture", captured, 10000)
    assert [k for k in open_keys(bank, "2099-01-01T00:00:00Z") if k.startswith(rid)] == [left]
    assert [k for k in open_keys(bank, "2020-01-01T00:00:00Z") if k.startswith(rid)] == []
    void(bank, rid, left)
    assert refused(open_keys, bank, "yesterday") == "INVALID_ARGUMENT"
