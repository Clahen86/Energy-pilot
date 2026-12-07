"""SolarAssistant's own integration (solar_assistant): the controls are named "inverters_1_…", without "growatt"."""
from energy_pilot.adapters import guess_profile

ENTS = ["select.inverters_1_work_mode_priority", "number.inverters_1_load_first_stop_discharge",
        "select.inverters_1_battery_first_grid_charge", "number.inverters_1_battery_first_charge_rate",
        "number.inverters_1_battery_first_stop_charge", "switch.inverters_1_battery_first_slot_1_enabled",
        "select.inverters_1_battery_first_slot_1_start", "select.inverters_1_battery_first_slot_1_end",
        "number.inverters_1_free_mode_discharge_rate", "number.inverters_1_free_mode_charge_rate",
        "number.inverters_1_load_first_stop_charge", "switch.inverters_1_grid_first_slot_1_enabled",
        "select.inverters_1_grid_first_slot_1_end"]


def test_a_growatt_sph_through_solarassistants_integration_is_found():
    assert guess_profile(ENTS, {"solar_assistant"}) == "growatt"
    assert guess_profile(ENTS, {"solar_assistant"}, model="SPH 6000TL3 BH-UP") == "growatt"


def test_another_inverter_through_it_isnt_taken_for_a_growatt():
    deye = ["number.inverters_1_capacity_point_1", "switch.inverters_1_grid_charge_point_1", "number.inverters_1_max_grid_charge_current"]
    assert guess_profile(deye, {"solar_assistant"}) != "growatt"
    assert guess_profile(ENTS, {"solar_assistant"}, model="MIN 6000TL-XH") != "growatt"
