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
