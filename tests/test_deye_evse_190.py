"""#190: Deye SUN-EVSE through ha-solarman's own charger profile - its power limit in watts, 0 stops it."""
from energy_pilot import adapters
from energy_pilot.control import _deye_evse

ENTS = ["number.deye_evse_charging_power_limit", "select.deye_evse_charging_start_mode", "switch.deye_evse_off_grid_charge_off"]


def _vals(calls):
    return [(c["data"]["entity_id"], c["data"].get("value")) for c in calls]


def test_start_sets_the_limit_in_watts_on_three_phases():
    assert _vals(adapters.charger_calls("charge", ENTS, "deye_evse", 16)) == [("number.deye_evse_charging_power_limit", 11000)]
    assert _vals(adapters.charger_calls("charge", ENTS, "deye_evse", 6)) == [("number.deye_evse_charging_power_limit", 4100)]
    assert _vals(adapters.charger_calls("charge", ENTS, "deye_evse", 12)) == [("number.deye_evse_charging_power_limit", 8200)]


def test_stop_is_zero_and_nothing_else_is_touched():
    assert _vals(adapters.charger_calls("stop", ENTS, "deye_evse", 16)) == [("number.deye_evse_charging_power_limit", 0)]


def test_only_the_chargers_own_solarman_number_makes_it_one():
    by_id = {"number.deye_evse_charging_power_limit": {"platform": "solarman"},
             "number.my_template_charging_power_limit": {"platform": "template"},
             "number.inverter_battery_max_charging_current": {"platform": "solarman"}}
    assert _deye_evse(["number.deye_evse_charging_power_limit"], by_id)
    assert not _deye_evse(["number.my_template_charging_power_limit"], by_id)
    assert not _deye_evse(["number.inverter_battery_max_charging_current"], by_id)
