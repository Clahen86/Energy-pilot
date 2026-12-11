"""#171: Alpha ESS through senalse/ha-alphaess-modbus (domain alphaess_modbus - not the hillview YAML package)."""
from energy_pilot import adapters

P = "alphaess_inverter"
ENTS = [f"switch.{P}_{k}" for k in ("force_charging", "force_charging_hold", "force_discharging", "force_discharging_hold", "dispatch")] \
    + [f"number.{P}_{k}" for k in ("force_charging_power", "force_charging_cutoff_soc", "force_charging_duration",
                                   "force_discharging_power", "force_discharging_cutoff_soc", "force_discharging_duration")]
HILLVIEW = ["input_boolean.alphaess_helper_force_charging", "input_boolean.alphaess_helper_force_discharging",
            "input_number.alphaess_helper_force_charging_power", "input_number.alphaess_helper_force_charging_cutoff_soc"]


def test_picked_by_platform_not_hillview():
    assert adapters.guess_profile(ENTS, {"alphaess_modbus"}) == "alphaess_senalse"
    assert adapters.guess_profile(HILLVIEW, {"template"}) == "alphaess_modbus"


def test_hold_and_charge():
    p = adapters.PROFILES["alphaess_senalse"]
    h = {c["data"]["entity_id"]: c for c in adapters.resolve(p["hold"], ENTS, {})}
    assert h[f"number.{P}_force_charging_power"]["data"]["value"] == 0
    assert h[f"switch.{P}_force_charging_hold"]["service"] == "turn_on"
    calls = adapters.resolve(p["charge"], ENTS, {"power_kw": 3.5, "target": 80})
    assert calls[-1]["data"]["entity_id"] == f"switch.{P}_force_charging" and calls[-1]["service"] == "turn_on"
    assert {c["data"]["entity_id"]: c for c in calls}[f"number.{P}_force_charging_cutoff_soc"]["data"]["value"] == 80
