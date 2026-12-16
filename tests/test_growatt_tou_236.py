"""#234/#236: a Growatt TL-XH through SolaX Modbus without VPP - run through its time slot 1."""
from energy_pilot import adapters

ENTS = ["select.solax_inverter_allow_grid_charge", "select.solax_inverter_time_1_mode", "select.solax_inverter_time_1_active",
        "time.solax_inverter_time_1_begin", "time.solax_inverter_time_1_end", "button.solax_inverter_time_1_update",
        "number.solax_inverter_charge_stop_soc_from_grid", "number.solax_inverter_max_charge_power_from_grid",
        "button.solax_inverter_time_1_clear", "select.solax_inverter_time_1_mode_vpp_unused"]
P = adapters.PROFILES["solax_modbus_growatt_tou"]


def _calls(intent, ctx=None):
    return adapters.resolve(P[intent], ENTS, ctx or {"target": 80, "power_kw": 2.5})


def test_found_and_picked_over_vpp():
    adapters.ALIASES = {}
    assert not adapters.missing(adapters.check({k: P[k] for k in ("normal", "hold", "charge")}, ENTS))
    assert adapters.guess_profile(ENTS, {"solax_modbus"}) == "solax_modbus_growatt_tou"


def test_hold_is_battery_first_all_day_without_grid_and_sent_last():
    c = _calls("hold")
    d = [(x["data"]["entity_id"], x["data"].get("option") or x["data"].get("time")) for x in c]
    assert ("select.solax_inverter_allow_grid_charge", "Disabled") in d
    assert ("select.solax_inverter_time_1_mode", "Battery First") in d and ("select.solax_inverter_time_1_active", "Enabled") in d
    assert ("time.solax_inverter_time_1_begin", "00:00:00") in d and ("time.solax_inverter_time_1_end", "23:59:00") in d
    assert c[-1]["service"] == "press" and c[-1]["data"]["entity_id"] == "button.solax_inverter_time_1_update"


def test_charge_sets_the_target_and_grid_charging():
    v = {x["data"]["entity_id"]: x["data"].get("value", x["data"].get("option")) for x in _calls("charge")}
    assert float(v["number.solax_inverter_charge_stop_soc_from_grid"]) == 80
    assert float(v["number.solax_inverter_max_charge_power_from_grid"]) == 2.5
    assert v["select.solax_inverter_allow_grid_charge"] == "Enabled"


def test_normal_turns_the_slot_off():
    c = _calls("normal")
    assert ("select.solax_inverter_time_1_active", "Disabled") in [(x["data"]["entity_id"], x["data"].get("option")) for x in c]
    assert c[-1]["service"] == "press"
