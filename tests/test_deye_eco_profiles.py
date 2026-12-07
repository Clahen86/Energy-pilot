"""Deye ESPHome name variants (Lewa-Reka), EcoFlow STREAM (ha_ecoflow_official), and controls found off the BMS."""
from energy_pilot import adapters
from energy_pilot.adapters import guess_profile
from energy_pilot.control import _profile_hits

LEWA = (["switch.deye_time_of_use", "switch.deye_battery_grid_charging", "select.deye_system_work_mode",
         "number.deye_max_sell_power", "switch.deye_solar_sell", "number.deye_maximum_battery_grid_charge_current"]
        + [f"number.deye_time_of_use_{n}_soc" for n in range(1, 7)] + [f"switch.deye_time_of_use_{n}_grid_charge" for n in range(1, 7)])


def test_lewa_reka_names_are_a_deye_esphome():
    assert guess_profile(LEWA, {"esphome"}) == "deye_esphome"


def test_a_time_points_own_grid_charge_isnt_the_global_one():
    assert adapters.hit(adapters._DEYE_GRID, "switch.deye_battery_grid_charging")
    assert adapters.hit(adapters._DEYE_GRID, "switch.deye_grid_charge")
    assert not adapters.hit(adapters._DEYE_GRID, "switch.deye_time_of_use_3_grid_charge")


ECO = ["select.stream_s3_control_point", "number.stream_s3_battery_target_power", "number.stream_s3_battery_discharge_power_limit",
       "number.stream_s3_battery_charge_power_limit", "number.stream_s3_soc_lower_limit"]


def test_ecoflow_stream_is_found():
    assert guess_profile(ECO, {"ha_ecoflow_official"}) == "ecoflow_official"


def test_the_inverters_controls_count_more_than_a_bms():
    bms = ["switch.jk_bms_charging", "switch.jk_bms_discharging", "switch.jk_bms_balancer", "number.jk_bms_balance_trigger_voltage"]
    assert _profile_hits(LEWA) > _profile_hits(bms)
