"""P0 exit criteria for the fleet subgraph (Requirements F1.1, F1.2; Design Doc section 4)."""
import httpx
from graphql import build_schema, GraphQLEnumType, GraphQLObjectType

from conftest import FLEET, REPO

VEHICLE_FIELDS = """
  id make model year vehicleClass seats transmission dailyRateCents
  location { id code name city state }
"""
CLASSES = {"ECONOMY", "COMPACT", "MIDSIZE", "FULLSIZE", "SUV", "LUXURY", "MINIVAN", "TRUCK"}


def all_vehicles(fleet):
    return fleet("{ vehicles {" + VEHICLE_FIELDS + "} }")["vehicles"]


# --- service rules -------------------------------------------------------------------------

def test_healthz():
    assert httpx.get(f"{FLEET}/healthz", timeout=5).status_code == 200


def test_no_rest_business_endpoints():
    for path in ("/vehicles", "/locations", "/api/vehicles", "/vehicles/1"):
        assert httpx.get(f"{FLEET}{path}", timeout=5).status_code == 404, path


def test_is_a_federation_subgraph(fleet):
    sdl = fleet("{ _service { sdl } }")["_service"]["sdl"]
    assert "@key" in sdl and "Vehicle" in sdl and "Location" in sdl


def test_entities_resolve_by_key(fleet):
    v = all_vehicles(fleet)[0]
    data = fleet(
        "query($r: [_Any!]!) { _entities(representations: $r) { ... on Vehicle { id make } ... on Location { id code } } }",
        {"r": [{"__typename": "Vehicle", "id": v["id"]}, {"__typename": "Location", "id": v["location"]["id"]}]},
    )
    assert data["_entities"] == [{"id": v["id"], "make": v["make"]}, {"id": v["location"]["id"], "code": v["location"]["code"]}]


def _type_ref(t: dict) -> str:
    if t["kind"] == "NON_NULL":
        return _type_ref(t["ofType"]) + "!"
    if t["kind"] == "LIST":
        return "[" + _type_ref(t["ofType"]) + "]"
    return t["name"]


TYPE_QUERY = """
query($n: String!) { __type(name: $n) {
  enumValues { name }
  fields { name
    args { name type { ...T } }
    type { ...T } } } }
fragment T on __Type { kind name ofType { kind name ofType { kind name ofType { kind name } } } }
"""


def test_served_schema_matches_contract(fleet):
    sdl = (REPO / "contracts/graphql/fleet.graphqls").read_text()
    sdl = sdl[sdl.index("type Query"):]  # drop the federation @link header
    contract = build_schema(sdl.replace('@key(fields: "id")', ""))
    for name, t in contract.type_map.items():
        if name.startswith("__") or not isinstance(t, (GraphQLObjectType, GraphQLEnumType)):
            continue
        served = fleet(TYPE_QUERY, {"n": name})["__type"]
        assert served is not None, f"type {name} is missing"
        if isinstance(t, GraphQLEnumType):
            assert {v["name"] for v in served["enumValues"]} == set(t.values), name
            continue
        got = {f["name"]: f for f in served["fields"] if not f["name"].startswith("_")}
        assert set(got) == set(t.fields), f"fields of {name}"
        for fname, f in t.fields.items():
            assert _type_ref(got[fname]["type"]) == str(f.type), f"{name}.{fname}"
            got_args = {a["name"]: _type_ref(a["type"]) for a in got[fname]["args"]}
            assert got_args == {a: str(arg.type) for a, arg in f.args.items()}, f"args of {name}.{fname}"


# --- F1.1: the catalogue -------------------------------------------------------------------

def test_locations(fleet):
    locs = fleet("{ locations { id code name city state } }")["locations"]
    assert len(locs) >= 4
    codes = [l["code"] for l in locs]
    assert codes == sorted(codes) and len(set(codes)) == len(codes)
    assert "DFW" in codes and "PLN" in codes
    assert len({l["id"] for l in locs}) == len(locs)
    for l in locs:
        assert l["name"] and l["city"] and len(l["state"]) == 2


def test_vehicles_catalogue(fleet):
    vs = all_vehicles(fleet)
    assert len(vs) >= 16
    ids = [v["id"] for v in vs]
    assert len(set(ids)) == len(ids)
    assert len({v["vehicleClass"] for v in vs}) >= 6
    loc_ids = {l["id"] for l in fleet("{ locations { id } }")["locations"]}
    for v in vs:
        assert v["make"] and v["model"]
        assert 2015 <= v["year"] <= 2027
        assert v["vehicleClass"] in CLASSES
        assert 2 <= v["seats"] <= 8
        assert v["transmission"] in {"AUTOMATIC", "MANUAL"}
        assert 1500 <= v["dailyRateCents"] <= 50000
        assert v["location"]["id"] in loc_ids  # invariant I1


def test_seed_is_deterministic(fleet):
    assert all_vehicles(fleet) == all_vehicles(fleet)
    assert [v["id"] for v in all_vehicles(fleet)] == sorted((v["id"] for v in all_vehicles(fleet)), key=int)


def test_vehicle_by_id(fleet):
    v = all_vehicles(fleet)[3]
    one = fleet("query($id: ID!) { vehicle(id: $id) {" + VEHICLE_FIELDS + "} }", {"id": v["id"]})["vehicle"]
    assert one == v


def test_vehicle_unknown_id_is_null(fleet):
    for bad in ("999999", "abc", "-1", ""):
        assert fleet("query($id: ID!) { vehicle(id: $id) { id } }", {"id": bad})["vehicle"] is None, bad


# --- F1.2: filters (invariant I2) ----------------------------------------------------------

def test_filter_by_location(fleet):
    everything = all_vehicles(fleet)
    for loc in fleet("{ locations { id } }")["locations"]:
        got = fleet("query($l: ID) { vehicles(locationId: $l) {" + VEHICLE_FIELDS + "} }", {"l": loc["id"]})["vehicles"]
        assert got == [v for v in everything if v["location"]["id"] == loc["id"]]
        assert got, "every seeded location has at least one vehicle"


def test_filter_by_class(fleet):
    everything = all_vehicles(fleet)
    for cls in sorted(CLASSES):
        got = fleet("query($c: VehicleClass) { vehicles(vehicleClass: $c) {" + VEHICLE_FIELDS + "} }", {"c": cls})["vehicles"]
        assert got == [v for v in everything if v["vehicleClass"] == cls]


def test_filters_combine(fleet):
    everything = all_vehicles(fleet)
    v = everything[0]
    got = fleet(
        "query($l: ID, $c: VehicleClass) { vehicles(locationId: $l, vehicleClass: $c) {" + VEHICLE_FIELDS + "} }",
        {"l": v["location"]["id"], "c": v["vehicleClass"]},
    )["vehicles"]
    assert v in got
    assert got == [x for x in everything if x["location"]["id"] == v["location"]["id"] and x["vehicleClass"] == v["vehicleClass"]]


def test_plano_has_no_luxury(fleet):
    """The seed guarantees one empty combination so the UI empty state can be tested (F1.3)."""
    pln = next(l for l in fleet("{ locations { id code } }")["locations"] if l["code"] == "PLN")
    got = fleet('query($l: ID) { vehicles(locationId: $l, vehicleClass: LUXURY) { id } }', {"l": pln["id"]})["vehicles"]
    assert got == []


def test_unknown_location_gives_empty_list(fleet):
    assert fleet('{ vehicles(locationId: "999999") { id } }')["vehicles"] == []


def test_bad_enum_is_a_graphql_error(fleet):
    body = fleet.raw("{ vehicles(vehicleClass: SPACESHIP) { id } }")
    assert body.get("errors") and not body.get("data")
