"""#164: Alpha ESS through Modbus TCP (hillviewlodge package) - found by its helpers, steered through them."""
from energy_pilot import adapters
from energy_pilot.control import YAML_CONTROLS

H = ["input_boolean.alphaess_helper_force_charging", "input_boolean.alphaess_helper_force_discharging",
     "input_number.alphaess_helper_force_charging_power", "input_number.alphaess_helper_force_charging_cutoff_soc",
     "input_number.alphaess_helper_force_charging_duration", "input_number.alphaess_helper_force_discharging_power",
     "input_number.alphaess_helper_force_discharging_cutoff_soc", "input_number.alphaess_helper_force_discharging_duration"]


def test_found_and_guessed():
    assert all(YAML_CONTROLS.match(e) for e in H)
    assert not YAML_CONTROLS.match("input_boolean.alphaess_helper_dispatch")
    assert adapters.guess_profile(H, {"modbus"}) == "alphaess_modbus"


def test_steps():
    p = adapters.PROFILES["alphaess_modbus"]
    ch = adapters.resolve(p["charge"], H, {"power_kw": 3.5, "target": 80, "min_soc": 10})
    assert [c["service"] for c in ch] == ["set_value", "set_value", "set_value", "turn_on"]
    assert ch[0]["data"]["value"] == 3.5 and ch[1]["data"]["value"] == 80 and ch[-1]["domain"] == "input_boolean"
    hold = adapters.resolve(p["hold"], H, {})
    assert hold[0]["data"] == {"entity_id": "input_number.alphaess_helper_force_charging_power", "value": 0}
    norm = adapters.resolve(p["normal"], H, {})
    assert [c["service"] for c in norm] == ["turn_off", "turn_off"]
