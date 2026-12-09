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


def test_two_equal_batteries_side_by_side_are_not_one():
    """#153: two equal batteries steered alike stay within 2 % - not taken for one battery seen twice."""
    st = {}
    for i in range(300):
        lvl = 30 + i / 10
        batteries.watch_twin(st, "sensor.ve2_soc", lvl, lvl + (1.5 if i % 3 else 0.5))
    assert not batteries.is_twin(st, "sensor.ve2_soc")


def test_old_counts_begin_again():
    st = {"sensor.x": {"n": 500, "same": 500, "lo": 20, "hi": 60}}
    batteries.watch_twin(st, "sensor.x", 50, 50)
    assert st["sensor.x"]["n"] == 1
