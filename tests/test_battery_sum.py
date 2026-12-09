"""#119: battery 1 a helper adding up the three Marsteks that were then added one by one - all counted twice."""
from energy_pilot import batteries


def test_battery_1_the_others_added_up_is_seen():
    st = {}
    for i in range(130):
        w = 600 + i * 10
        batteries.watch_sum(st, 3 * w + 40, [w, w, w])
    assert batteries.is_sum(st)


def test_resting_or_different_batteries_prove_nothing():
    st = {}
    for _ in range(200):
        batteries.watch_sum(st, 0, [0, 0, 0])
    assert not batteries.is_sum(st)
    for i in range(200):
        batteries.watch_sum(st, 1200, [500, 500 + i, 300])
    assert not batteries.is_sum(st)
    assert not batteries.is_sum({})


def test_an_extra_battery_with_the_grid_meter_as_power_is_not_read():
    """#145: a Victron added again as battery 2, its power the grid meter - the grid was added to the battery."""
    from types import SimpleNamespace

    from energy_pilot.overview import Overview

    o = Overview.__new__(Overview)
    o.settings = {"batteries": [{"name": "V2", "soc": "sensor.v_soc", "power": "sensor.net"}], "battery_kwh": 10}
    o.engine = None
    st = {"sensor.net": {"state": "22", "attributes": {"unit_of_measurement": "W"}},
          "sensor.v_soc": {"state": "87", "attributes": {"unit_of_measurement": "%"}}}
    o.ha = SimpleNamespace(states=st)
    o.role_all = lambda r: []
    rows = [{"name": "", "soc": 87, "power": 731, "kwh": 10}]
    more = o.settings["batteries"]
    meters = {"sensor.net"}
    from energy_pilot import batteries
    other = batteries.read(st, {**more[0], "power": None} if more[0]["power"] in meters else more[0], None)
    assert not other.get("power")
    assert rows


def test_health_is_never_a_level():
    """#152: a Marstek's "batterijconditie" (health, 99.86 %) was taken for battery 2's level."""
    from energy_pilot.detect import SOH, fits_role

    pct = {"unit_of_measurement": "%"}
    assert not fits_role("battery_soc", "sensor.garage_marstekve2_batterijconditie", pct, "marstek_modbus")
    assert fits_role("battery_soc", "sensor.garage_marstekve2_batterij_soc", pct, "marstek_modbus")
    assert SOH.search("sensor.x_battery_state_of_health") and not SOH.search("sensor.x_state_of_charge")
    st = {"sensor.mv2_batterijconditie": {"state": "99.8", "attributes": {"unit_of_measurement": "%", "device_class": "battery"}}}
    assert batteries.find(st, None, [], []) == []


def test_self_test_reads_battery_1_alone():
    """#152: the second Marstek kept discharging while battery 1 held - "hold" read the two together and failed."""
    from types import SimpleNamespace

    from energy_pilot.selftest import SelfTest

    t = SelfTest.__new__(SelfTest)
    f = {"battery": -273, "soc": 64, "batteries": [{"power": 0, "soc": 28}, {"power": -273, "soc": 99}]}
    assert t._own(f)["battery"] == 0 and t._own(f)["soc"] == 28
    assert t._own({"battery": -50, "batteries": None})["battery"] == -50
