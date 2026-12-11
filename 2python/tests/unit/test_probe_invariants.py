"""The playtester's invariant checker must be able to fail: feed it hand-made bad data."""
import importlib.util
import pathlib

PATH = pathlib.Path(__file__).resolve().parents[3] / "scripts" / "probes" / "invariants.py"
spec = importlib.util.spec_from_file_location("invariants", PATH)
inv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inv)


def res(code, vehicle, start, end, status="CONFIRMED", days=1, rate=10000, sub=10000, tax=825, total=10825):
    return {"confirmationCode": code, "status": status, "vehicle": {"id": vehicle}, "pickupAt": start, "returnAt": end,
            "days": days, "dailyRateCents": rate, "subtotalCents": sub, "taxCents": tax, "totalCents": total}


A = res("SQ-A", "1", "2040-01-01T10:00:00Z", "2040-01-02T10:00:00Z")


def test_good_data_passes():
    b = res("SQ-B", "1", "2040-01-02T10:00:00Z", "2040-01-03T10:00:00Z")  # back to back is fine
    other = res("SQ-C", "2", "2040-01-01T10:00:00Z", "2040-01-02T10:00:00Z")
    assert inv.check_i3([A, b, other]) == [] and inv.check_i4([A, b, other]) == []


def test_i3_reports_overlap_and_ignores_cancelled():
    b = res("SQ-B", "1", "2040-01-01T20:00:00Z", "2040-01-03T10:00:00Z")
    assert len(inv.check_i3([A, b])) == 1
    assert inv.check_i3([A, {**b, "status": "CANCELLED"}]) == []


def test_i4_reports_wrong_price():
    assert len(inv.check_i4([{**A, "taxCents": 800, "totalCents": 10800}])) == 1
    assert len(inv.check_i4([{**A, "days": 2}])) == 1
    long = res("SQ-L", "1", "2040-01-01T10:00:00Z", "2040-01-02T10:00:01Z", days=2, sub=20000, tax=1650, total=21650)
    assert inv.check_i4([long]) == []


def test_i5_reports_cancelled_vehicle_still_held():
    c = {**A, "status": "CANCELLED"}
    assert len(inv.check_i5([c], lambda p, r: set())) == 1
    assert inv.check_i5([c], lambda p, r: {"1"}) == []
    held = res("SQ-B", "1", "2040-01-01T12:00:00Z", "2040-01-01T18:00:00Z")  # another live booking explains it
    assert inv.check_i5([c, held], lambda p, r: set()) == []


def test_i1_and_i2_report_violations():
    assert len(inv.check_i1([{"id": "1", "location": {"id": "9"}}], [{"id": "1"}])) == 1
    v = {"id": "1", "vehicleClass": "SUV", "location": {"id": "1"}}
    assert inv.check_i2([v], [v], {"locationId": "1"}, []) == []
    assert len(inv.check_i2([], [v], {"locationId": "2"}, [])) == 2  # not in the full list, wrong location
    flt = {"pickupAt": "2040-01-01T12:00:00Z", "returnAt": "2040-01-01T13:00:00Z"}
    assert len(inv.check_i2([v], [v], flt, [A])) == 1


def test_i6_reports_a_code_in_two_accounts():
    assert inv.check_i6({"a": [A], "b": [res("SQ-B", "1", "2040-02-01T10:00:00Z", "2040-02-02T10:00:00Z")]}) == []
    assert len(inv.check_i6({"a": [A], "b": [A]})) == 1


def test_i7_reports_a_readable_foreign_code():
    accounts = {"a": [A], "b": []}
    assert inv.check_i7(accounts, lambda acc, code: None) == []
    assert len(inv.check_i7(accounts, lambda acc, code: {"confirmationCode": code})) == 1
    assert inv.check_i7(accounts, lambda acc, code: {"x": 1} if acc == "a" else None) == []  # reading your own is fine


def test_i3_and_i5_look_across_accounts():
    b = res("SQ-B", "1", "2040-01-01T20:00:00Z", "2040-01-03T10:00:00Z")
    assert len(inv.check_i3([A] + [b])) == 1  # two accounts' bookings, pooled
    c = {**A, "confirmationCode": "SQ-C", "status": "CANCELLED"}
    assert inv.check_i5([c], lambda p, r: set()) != []
    assert inv.check_i5([c], lambda p, r: set(), [c, b]) == []  # another account's live booking holds the car
