"""#131: one Growatt battery seen through two integrations showed up as two batteries."""
from energy_pilot import batteries
from energy_pilot.detect import fits_role


def test_same_level_for_two_hours_while_moving_is_a_twin():
    st = {}
    for i in range(130):
        lvl = 40 + i / 10  # battery 1 rises 13 %
        batteries.watch_twin(st, "sensor.gw_soc", lvl, lvl - 1)
    assert batteries.is_twin(st, "sensor.gw_soc")


def test_two_idle_full_batteries_are_not():
    st = {}
    for _ in range(300):
        batteries.watch_twin(st, "sensor.b2_soc", 100, 100)
    assert not batteries.is_twin(st, "sensor.b2_soc")


def test_a_battery_of_its_own_is_not():
    st = {}
    for i in range(300):
        batteries.watch_twin(st, "sensor.b2_soc", 30 + i / 10, 70 - i / 20)
    assert not batteries.is_twin(st, "sensor.b2_soc")


def test_solar_input_is_never_battery_power():
    assert not fits_role("battery_power", "sensor.batterij_input_1_wattage", {"unit_of_measurement": "W", "device_class": "power"}, None)
    assert fits_role("battery_power", "sensor.growatt_battery_battery_power", {"unit_of_measurement": "W", "device_class": "power"}, None)
