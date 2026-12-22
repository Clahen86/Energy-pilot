"""#298: a Sofar G3 takes its passive powers only in one Modbus write; input_number in an own profile."""

from energy_pilot import adapters
from energy_pilot.control import _custom_kind

POOL = ["select.inverter_storage_control_mode", "number.inverter_passive_grid_power",
        "number.inverter_passive_minimum_battery_power", "number.inverter_passive_maximum_battery_power"]
SOL = {"solarman_device": "dev1", "solarman_field": "address"}


def _writes(calls):
    return [c for c in calls if c["service"] == "write_multiple_registers"]


def test_charge_is_one_block_write_high_word_first():
    calls = adapters.resolve(adapters.PROFILES["sofar"]["charge"], POOL, {"power_w": 20000, **SOL})
    w = _writes(calls)
    assert len(w) == 1 and calls[0]["service"] == "select_option"  # Passive first: a G3 in Self Use refuses the block
    assert w[0]["whole"]
    assert w[0]["data"] == {"device": "dev1", "address": 4487, "values": [0, 0, 0, 20000, 0, 20000]}
    assert [c["data"].get("option") for c in calls if c["service"] == "select_option"] == ["Passive"]
    assert not [c for c in calls if c["service"] == "set_value"]


def test_selling_is_negative_in_twos_complement():
    calls = adapters.resolve(adapters.PROFILES["sofar"]["export"], POOL, {"power_w": 20000, **SOL})
    assert _writes(calls)[0]["data"]["values"] == [0, 0, 65535, 45536, 65535, 45536]  # Solarman's own example


def test_hold_lets_the_sun_charge():
    calls = adapters.resolve(adapters.PROFILES["sofar"]["hold"], POOL, {"max_charge_w": 5000, **SOL})
    assert _writes(calls)[0]["data"]["values"] == [0, 0, 0, 0, 0, 5000]


def test_register_field_and_no_device_falls_back_to_the_numbers():
    calls = adapters.resolve(adapters.PROFILES["sofar"]["charge"], POOL,
                             {"power_w": 3000, "solarman_device": "d", "solarman_field": "register"})
    assert _writes(calls)[0]["data"]["register"] == 4487
    calls = adapters.resolve(adapters.PROFILES["sofar"]["charge"], POOL, {"power_w": 3000})
    assert not _writes(calls)
    sets = [(c["data"]["entity_id"], c["data"]["value"]) for c in calls if c["service"] == "set_value"][:3]
    assert sets == [("number.inverter_passive_grid_power", 0), ("number.inverter_passive_minimum_battery_power", 3000),
                    ("number.inverter_passive_maximum_battery_power", 3000)]


def test_own_profile_input_helpers_are_set_not_switched_on():
    assert _custom_kind("input_number.x", "on") == "number"
    assert _custom_kind("input_select.x", "on") == "select"
    assert _custom_kind("input_button.x", "on") == "press"
    assert _custom_kind("switch.x", "on") == "on" and _custom_kind("number.x", "number") == "number"
    calls = adapters.resolve([("input_number.x", _custom_kind("input_number.x", "on"), "{power_w}")], ["input_number.x"], {"power_w": 1500})
    assert calls == [{"domain": "input_number", "service": "set_value", "data": {"entity_id": "input_number.x", "value": "1500"}}] \
        or calls[0]["service"] == "set_value"


def test_the_block_is_never_split_and_passive_gets_a_moment():
    from energy_pilot.control import SETTLE_S, Controller
    import re

    calls = adapters.resolve(adapters.PROFILES["sofar"]["charge"], POOL, {"power_w": 3000, **SOL})
    assert Controller._split(_writes(calls)[0]) == []  # its registers only exist as one block
    assert any(re.search(p, "select.inverter_storage_control_mode") for p in SETTLE_S)
