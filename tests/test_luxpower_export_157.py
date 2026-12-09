"""#157: Luxpower's sell lowers the on-grid cut-off first - hold had left it at the level then."""
from energy_pilot import adapters

E = ["switch.lxp_ac_charging", "number.lxp_on_grid_cut_off_soc", "number.lxp_forced_discharge_power",
     "number.lxp_forced_discharge_soc_limit", "switch.lxp_forced_discharge"]


def test_export_lowers_cut_off():
    calls = adapters.resolve(adapters.PROFILES["luxpower"]["export"], E, {"rate": 80, "min_soc": 10})
    ids = [c["data"]["entity_id"] for c in calls]
    assert ids.index("number.lxp_on_grid_cut_off_soc") < ids.index("switch.lxp_forced_discharge")
    assert next(c for c in calls if c["data"]["entity_id"] == "number.lxp_on_grid_cut_off_soc")["data"]["value"] == 10
