"""#258: Solinteg's floor is "battery SOC min on grid", not its peak shaving minimum."""

from energy_pilot.checks import inverter_floors


def test_solinteg_floor():
    st = {"number.solinteg_inverter_peak_shaving_minimum_soc": {"state": "10", "attributes": {"unit_of_measurement": "%"}},
          "number.solinteg_inverter_battery_soc_min_on_grid": {"state": "15", "attributes": {"unit_of_measurement": "%"}},
          "number.solinteg_inverter_charge_cutoff_soc": {"state": "100", "attributes": {"unit_of_measurement": "%"}}}
    assert inverter_floors(st, list(st)) == [("solinteg_inverter_battery_soc_min_on_grid", 15.0)]
