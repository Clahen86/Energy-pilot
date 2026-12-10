"""#163: Luxpower charges from the grid and discharges by force only inside its own time window - set to the lease."""
from energy_pilot.adapters import PROFILES, resolve

CTX = {"min_soc": 10, "soc": 50, "soc_floor": 50, "target": 90, "rate": 50, "lease_from": "10:00", "lease_to": "16:00"}
ENTS = ["switch.lxp_ac_charging", "switch.lxp_forced_discharge", "number.lxp_on_grid_cut_off_soc", "number.lxp_ac_charge_power",
        "number.lxp_ac_charge_end_soc", "number.lxp_forced_discharge_power", "number.lxp_forced_discharge_soc_limit",
        "time.lxp_ac_charging_start_time", "time.lxp_ac_charging_end_time", "time.lxp_ac_charging_start_time_1",
        "time.lxp_forced_discharge_start_time", "time.lxp_forced_discharge_end_time", "time.lxp_forced_discharge_start_time_1_mon"]


def _ids(intent, ents=ENTS):
    return [c["data"].get("entity_id") for c in resolve(PROFILES["luxpower"][intent], ents, CTX)]


def test_export_sets_the_window_before_the_switch():
    ids = _ids("export")
    assert ids.index("time.lxp_forced_discharge_start_time") < ids.index("switch.lxp_forced_discharge")
    assert "time.lxp_forced_discharge_end_time" in ids and "time.lxp_forced_discharge_start_time_1_mon" not in ids


def test_charge_sets_the_window():
    ids = _ids("charge")
    assert ids.index("time.lxp_ac_charging_end_time") < ids.index("switch.lxp_ac_charging")
    assert "time.lxp_ac_charging_start_time_1" not in ids


def test_without_time_entities_still_works():
    ids = _ids("export", [e for e in ENTS if not e.startswith("time.")])
    assert "switch.lxp_forced_discharge" in ids
