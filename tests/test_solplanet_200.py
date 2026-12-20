"""#198: SolPlanet by its own schedule. #200: a home's own integration's profile, never another make's that half fits."""
from datetime import datetime

from energy_pilot import adapters
from energy_pilot.adapters import guess_profile

SP = ["select.solplanet_battery_work_mode", "number.solplanet_battery_soc_min", "number.solplanet_battery_soc_max",
      "number.solplanet_battery_schedule_input_power", "number.solplanet_battery_schedule_output_power"]


def test_solplanet_is_guessed():
    assert guess_profile(SP, {"solplanet"}) == "solplanet"


def test_solplanet_slot_stays_inside_the_day():
    w = adapters.alpha_windows(datetime(2026, 12, 21, 14, 40))
    assert (w["sp_day"], w["sp_h"], w["sp_m"], w["sp_dur"]) == ("Mon", 14, 30, 2)
    w = adapters.alpha_windows(datetime(2026, 12, 22, 23, 40))
    assert (w["sp_day"], w["sp_h"], w["sp_m"], w["sp_dur"]) == ("Tus", 23, 0, 1)
    w = adapters.alpha_windows(datetime(2026, 12, 22, 22, 50))
    assert (w["sp_h"], w["sp_m"], w["sp_dur"]) == (22, 30, 1)


def test_charge_calls():
    ctx = {"device_id": "dev", "power_w": 2000, **adapters.alpha_windows(datetime(2026, 12, 21, 3, 5))}
    calls = adapters.resolve(adapters.PROFILES["solplanet"]["charge"], SP, ctx)
    slot = next(c for c in calls if c["service"] == "set_schedule_slot")
    assert slot["data"] == {"device_id": "dev", "day": "Mon", "start_hour": 3, "start_minute": 0, "duration": 2, "mode": "charge"}


def test_offgrid_profile_not_taken_for_zendure():
    zendure = ["select.solarflow_ac_mode", "number.solarflow_charge_limit", "select.solarflow_output_source_priority"]
    assert guess_profile(zendure, {"zendure_ha"}) != "offgrid_esphome"
