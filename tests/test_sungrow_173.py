"""#173: Sungrow SH-RT kept discharging at the last forced power after Forced mode - normal sets it to 0 first, and a
stored unsafe fix (normal -> "External EMS") is never used."""
from energy_pilot import adapters
from energy_pilot.control import safe_shared_fix

ENTS = ["select.ems_mode", "select.battery_forced_charge_discharge_cmd", "number.battery_forced_charge_discharge_power"]


def test_normal_zeroes_forced_power_first():
    calls = adapters.resolve(adapters.PROFILES["sungrow"]["normal"], ENTS, {"max_power_w": 5000, "max_charge_w": 5000})
    assert calls[0]["data"] == {"entity_id": "number.battery_forced_charge_discharge_power", "value": "0"} or \
        calls[0]["data"] == {"entity_id": "number.battery_forced_charge_discharge_power", "value": 0}
    assert [c["data"]["entity_id"] for c in calls][-1] == "select.ems_mode"


def test_hold_zeroes_forced_power():
    calls = adapters.resolve(adapters.PROFILES["sungrow"]["hold"], ENTS, {})
    assert any(c["data"]["entity_id"].endswith("forced_charge_discharge_power") and str(c["data"]["value"]) == "0" for c in calls)


def test_external_ems_fix_is_unsafe():
    assert not safe_shared_fix("normal", "Self-consumption mode (default)", "External EMS")
