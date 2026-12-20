"""#198: SolPlanet by its own schedule. #200: a home's own integration's profile, never another make's that half fits."""
from datetime import datetime

from energy_pilot import adapters
from energy_pilot.adapters import guess_profile

SP = ["select.solplanet_battery_work_mode", "number.solplanet_battery_soc_min", "number.solplanet_battery_soc_max",
      "number.solplanet_battery_schedule_input_power", "number.solplanet_battery_schedule_output_power"]


def test_solplanet_is_guessed():
    assert guess_profile(SP, {"solplanet"}) == "solplanet"


def test_charge_calls():
    """#277: Reserve power mode with SOC min at the target and SOC max above it - no schedule services needed."""
    ctx = {"target": 80, "min_soc": 10, "soc_floor": 55}
    calls = adapters.resolve(adapters.PROFILES["solplanet"]["charge"], SP, ctx)
    assert [(c["data"]["entity_id"], c["data"].get("value", c["data"].get("option"))) for c in calls] == [
        ("number.solplanet_battery_soc_max", 100), ("number.solplanet_battery_soc_min", 80),
        ("select.solplanet_battery_work_mode", "re:reserve")]
    assert all(c["domain"] != "solplanet" for steps in ("normal", "hold", "charge") for c in adapters.resolve(adapters.PROFILES["solplanet"][steps], SP, ctx))
    assert adapters.resolve(adapters.PROFILES["solplanet"]["charge"], SP, {**ctx, "target": 100})[1]["data"]["value"] == 99


def test_offgrid_profile_not_taken_for_zendure():
    zendure = ["select.solarflow_ac_mode", "number.solarflow_charge_limit", "select.solarflow_output_source_priority"]
    assert guess_profile(zendure, {"zendure_ha"}) != "offgrid_esphome"
