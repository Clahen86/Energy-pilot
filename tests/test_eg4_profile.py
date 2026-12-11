"""EG4 through joyfulhouse/eg4_web_monitor (Luxpower firmware, its own entity names)."""
from energy_pilot import adapters

P = "18kpv_1234567890"
ENTS = [f"switch.{P}_ac_charge_mode", f"switch.{P}_forced_discharge_mode", f"switch.{P}_grid_sell_back",
        f"number.{P}_ac_charge_power", f"number.{P}_ac_charge_soc_limit", f"number.{P}_system_charge_soc_limit",
        f"number.{P}_on_grid_soc_cut_off", f"number.{P}_off_grid_soc_cut_off", f"number.{P}_forced_discharge_power",
        f"number.{P}_forced_discharge_soc_limit", f"time.{P}_ac_charge_start_time_1", f"time.{P}_ac_charge_end_time_1",
        f"time.{P}_forced_discharge_start_time_1", f"time.{P}_forced_discharge_end_time_1", f"sensor.{P}_state_of_charge"]
CTX = {"min_soc": 10, "hold_soc": 55, "target": 90, "power_kw": 5.0, "lease_from": "10:00", "lease_to": "11:15"}


def _by(calls):
    return {c["data"]["entity_id"]: c for c in calls}


def test_eg4_picked():
    assert adapters.guess_profile(ENTS, {"eg4_web_monitor"}) == "eg4_web_monitor"
    assert adapters.guess_profile(ENTS, {"eg4_web_monitor"}, "18kPV") == "eg4_web_monitor"


def test_eg4_charge_sets_ac_soc_not_system_ceiling():
    c = _by(adapters.resolve(adapters.PROFILES["eg4_web_monitor"]["charge"], ENTS, CTX))
    assert c[f"number.{P}_ac_charge_soc_limit"]["data"]["value"] == 90
    assert f"number.{P}_system_charge_soc_limit" not in c
    assert c[f"number.{P}_ac_charge_power"]["data"]["value"] == 5.0
    assert c[f"time.{P}_ac_charge_start_time_1"]["data"]["time"] == "10:00:00"
    assert c[f"switch.{P}_ac_charge_mode"]["service"] == "turn_on"


def test_eg4_hold_and_export():
    p = adapters.PROFILES["eg4_web_monitor"]
    h = _by(adapters.resolve(p["hold"], ENTS, CTX))
    assert h[f"number.{P}_on_grid_soc_cut_off"]["data"]["value"] == 55
    assert f"number.{P}_off_grid_soc_cut_off" not in h
    e = _by(adapters.resolve(p["export"], ENTS, CTX))
    assert e[f"switch.{P}_forced_discharge_mode"]["service"] == "turn_on"
    assert e[f"number.{P}_forced_discharge_soc_limit"]["data"]["value"] == 10
