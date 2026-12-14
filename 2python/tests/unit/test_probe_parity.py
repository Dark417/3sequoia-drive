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
    assert a == {"data": {"register": {"token": "<token1>", "user": {"id": "<user1>", "email": "a@x.io"}}}}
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
