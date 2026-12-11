"""#175: a Deye on another ESPHome config ("Time Of Use Enable", no grid-charge switch), the level from a BMS sensor
without a device - the hand-picked profile's controls found on the Deye's device, not on the Enphase Envoy's."""
from energy_pilot import adapters
from energy_pilot.control import _chosen_device

D = "deye_a_deye_a_sun12k"
DEYE = [f"switch.{D}_time_of_use_enable", f"select.{D}_general_limit_control_mode"] \
    + [f"number.{D}_time_of_use_time_point_{n}_capacity" for n in range(1, 7)] \
    + [f"switch.{D}_time_point_{n}_charge_enable" for n in range(1, 7)]
ENVOY = ["number.envoy_1_pv_limit", "switch.envoy_1_production", "switch.envoy_1_pv_limit_enabled"]


def _reg():
    return [{"entity_id": e, "device_id": "deye", "platform": "esphome"} for e in DEYE] + \
        [{"entity_id": e, "device_id": "envoy", "platform": "enphase_envoy"} for e in ENVOY]


def test_chosen_profile_finds_its_device():
    dev, plat, found = _chosen_device(adapters.PROFILES["deye_esphome"], _reg())
    assert (dev, plat) == ("deye", "esphome") and set(found) == set(DEYE)


def test_no_device_with_half_the_controls():
    assert _chosen_device(adapters.PROFILES["deye_esphome"], [r for r in _reg() if r["device_id"] == "envoy"]) is None


def test_time_of_use_enable_and_no_grid_switch():
    p = adapters.PROFILES["deye_esphome"]
    steps = {i: p[i] for i in ("normal", "hold", "charge")}
    assert not adapters.missing(adapters.check(steps, DEYE, p.get("optional")))
    calls = adapters.resolve(p["charge"], DEYE, {"target": 80, "grid_charge": True, "charge_a": 50})
    ids = {c["data"]["entity_id"]: c for c in calls}
    assert ids[f"switch.{D}_time_of_use_enable"]["service"] == "turn_on"
    assert ids[f"switch.{D}_time_point_3_charge_enable"]["service"] == "turn_on"
    assert ids[f"number.{D}_time_of_use_time_point_6_capacity"]["data"]["value"] == 80
