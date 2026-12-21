"""#266: a Growatt on SolaX Modbus with both a time slot and the VPP controls, but no "allow grid charge": the VPP
profile, which has every control it needs, wins over the TOU one that only half fits."""
from energy_pilot import adapters as a

ENTS = ['button.growatt2_active_power_not_limited', 'button.growatt2_reactive_power_not_limited', 'button.growatt2_sync_rtc', 'button.growatt2_time_1_clear', 'button.growatt2_time_1_update', 'button.growatt2_time_2_clear', 'button.growatt2_time_2_update', 'button.growatt2_time_3_clear', 'button.growatt2_time_3_update', 'button.growatt2_time_4_clear', 'button.growatt2_time_4_update', 'button.growatt2_time_5_clear', 'button.growatt2_time_5_update', 'button.growatt2_time_6_clear', 'button.growatt2_time_6_update', 'button.growatt2_time_7_clear', 'button.growatt2_time_7_update', 'button.growatt2_time_8_clear', 'button.growatt2_time_8_update', 'button.growatt2_time_9_clear', 'button.growatt2_time_9_update', 'button.growatt2_time_slot_1', 'button.growatt2_time_slot_clear', 'button.growatt2_time_slot_clear_1_4', 'button.growatt2_time_slot_clear_5_9', 'number.growatt2_active_power_limit', 'number.growatt2_ems_charging_rate', 'number.growatt2_ems_charging_stop_soc', 'number.growatt2_ems_discharging_rate', 'number.growatt2_ems_discharging_stop_soc', 'number.growatt2_ems_discharging_stop_soc_on_grid', 'number.growatt2_grid_export_limit', 'number.growatt2_inverter_charge_stop_soc_from_grid', 'number.growatt2_inverter_max_charge_power_from_grid', 'number.growatt2_inverter_peak_export_limit', 'number.growatt2_inverter_peak_import_limit', 'number.growatt2_inverter_reserved_soc_for_peak_shaving', 'number.growatt2_inverter_vpp_ac_charge_max_power', 'number.growatt2_inverter_vpp_ac_charge_max_power_2', 'number.growatt2_inverter_vpp_power', 'number.growatt2_inverter_vpp_time', 'number.growatt2_reactive_power_limit', 'select.growatt2_charger_switch', 'select.growatt2_inverter_peak_shaving_active', 'select.growatt2_inverter_reserved_soc_for_peak_shaving_active', 'select.growatt2_inverter_switch', 'select.growatt2_inverter_vpp_remote_control', 'select.growatt2_inverter_vpp_status', 'select.growatt2_limit_grid_export', 'select.growatt2_time_1_begin', 'select.growatt2_time_1_enabled', 'select.growatt2_time_1_end', 'select.growatt2_time_1_mode', 'select.growatt_inverter_growatt2_inverter_vpp_allow_ac_charging', 'time.growatt_inverter_growatt2_inverter_time_1_begin', 'time.growatt_inverter_growatt2_inverter_time_1_end']


def test_the_profile_that_fits_whole_wins():
    """#282: its "Allow Grid Charge" is "charger_switch" - the time slot profile fits whole, and its VPP controls
    (left from an older firmware, "unknown") never moved the battery."""
    assert a.guess_profile(ENTS, {"solax_modbus"}, "growatt2 Inverter") == "solax_modbus_growatt_tou"


def test_vpp_only_takes_the_vpp_profile():
    vpp = [e for e in ENTS if "time_" not in e and "charger_switch" not in e and "from_grid" not in e]
    assert a.guess_profile(vpp, {"solax_modbus"}, "growatt2 Inverter") == "solax_modbus_growatt"


def test_a_tl_xh_with_allow_grid_charge_keeps_the_tou_profile():
    tou = [e for e in ENTS if "vpp" not in e] + ["select.growatt2_allow_grid_charge"]
    assert a.guess_profile(tou, {"solax_modbus"}, "growatt2 Inverter") == "solax_modbus_growatt_tou"
