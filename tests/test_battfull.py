"""A car on "Sun" isn't kept waiting for a full battery: a battery at 98 % that takes 15 W while 3 kW is sold
(a report from New Zealand) leaves the sun to the car - and gets it back when it takes more again."""

from types import SimpleNamespace

from energy_pilot.battfull import Spill, limit_w
from energy_pilot.carspeed import decide
from energy_pilot.control import Controller

SELLING = {"grid": -3000.0, "battery": 15.0, "ev": 0.0, "grid_measured": True, "pv": 5900.0, "house": 2900.0, "plug": True}


def _sell(f, i):
    return {**f, "grid": f["grid"] - 10 * i}  # a real meter moves a little


def _full(s, f=SELLING, start=0.0):
    out = None
    for i, t in enumerate((start, start + 60, start + 120)):
        out = s.update(_sell(f, i), "normal", t)
    return out


def test_selling_for_two_minutes_means_full():
    s = Spill()
    assert s.update(_sell(SELLING, 0), "normal", 0) is None and s.update(_sell(SELLING, 1), "normal", 60) is None
    assert s.update(_sell(SELLING, 2), "normal", 120) == 15.0


def test_readings_close_together_count_once():
    s = Spill()
    for i, t in enumerate((0, 5, 10, 15, 20, 120)):
        out = s.update(_sell(SELLING, i), "normal", t)
    assert out is None  # only two real readings so far
    assert s.update(_sell(SELLING, 9), "normal", 180) == 15.0


def test_a_frozen_meter_is_not_selling():
    s = Spill()
    for t in (0, 60, 120, 180):
        out = s.update(SELLING, "normal", t)
    assert out is None


def test_not_without_a_real_meter_or_with_a_car_on_or_the_battery_emptying():
    for f in ({**SELLING, "grid_measured": False}, {**SELLING, "ev": 1600.0}, {**SELLING, "battery": -500.0},
              {**SELLING, "grid": -100.0}):
        assert _full(Spill(), f) is None, f


def test_kept_while_the_car_charges_and_through_a_cloud():
    s = Spill()
    _full(s)
    charging = {**SELLING, "grid": 0.0, "ev": 1600.0, "battery": 5.0}
    assert s.update(charging, "normal", 200) == 15.0
    cloud = {**charging, "battery": -900.0}
    assert s.update(cloud, "normal", 260) == 15.0 and s.update(cloud, "normal", 380) == 15.0  # 2 minutes: bridged
    assert s.update(cloud, "normal", 450) is None  # emptying for 3 minutes: the sun no longer covers


def test_forgotten_when_the_battery_takes_more_or_its_plan_changes():
    s = Spill()
    _full(s)
    more = {**SELLING, "grid": 0.0, "ev": 1600.0, "battery": 3000.0}  # the car on, and the battery takes more again
    assert s.update(more, "normal", 200) == 15.0  # a moment: kept
    assert s.update(more, "normal", 330) is None  # 2 minutes: it wasn't full
    s = Spill()
    _full(s)
    assert s.update(SELLING, "hold", 200) == 15.0  # a hold lets it take the sun as normal does
    assert s.update(SELLING, "charge", 260) is None


def test_the_bms_limit():
    st = {"sensor.goodwe_battery_charge_limit": {"state": "10", "attributes": {"unit_of_measurement": "A"}},
          "sensor.goodwe_battery_discharge_limit": {"state": "0", "attributes": {"unit_of_measurement": "A"}},
          "sensor.battery_charge_limit_soc": {"state": "90", "attributes": {"unit_of_measurement": "%"}}}
    assert limit_w(st, 50.0) == 500.0
    assert limit_w({"sensor.victron_max_charge_current": {"state": "2", "attributes": {"unit_of_measurement": "kW"}}}, 50) == 2000
    assert limit_w({"sensor.pv_power": {"state": "3000", "attributes": {"unit_of_measurement": "W"}}}, 50) is None
    for e in ("sensor.ev_charge_current_limit", "sensor.ups_battery_max_charge_current", "sensor.wallbox_charge_current_limit"):
        assert limit_w({e: {"state": "0", "attributes": {"unit_of_measurement": "A"}}}, 50) is None, e


def _ctl(soc=98, states=None):
    c = Controller.__new__(Controller)
    c.engine = SimpleNamespace(settings=lambda: SimpleNamespace(grid_charge=False, max_soc=100, max_charge_kw=8.0))
    c.ha = SimpleNamespace(states=states or {})
    c._battery_volt = lambda: 50.0
    return c


def test_the_report_the_car_starts_on_the_sun_sold():
    """11:05 that day: 5.9 kW sun, 3.5 kW house, the battery at 98 % taking 15 W, 2.4 kW sold - the car (an on/off
    1.6 kW switch) waited. Now it starts once the selling has been seen for 2 minutes."""
    f = {**SELLING, "pv": 5916.0, "house": 3461.0, "grid": -2443.0, "soc": 98}
    st = {"charger_kw": 1.6, "onoff": True, "ev_mode": "solar", "ev_follow_sun": True}
    c = _ctl()
    assert c._batt_reserve(f, "normal") == 8000  # not yet seen: the battery's full power is kept for it
    assert not decide(f, {**st, "batt_sun_w": 8000}, True, False, 20, False)["charge"]
    c.spill._seen = [(t - 200, b, g) for t, b, g in c.spill._seen]  # the readings were minutes apart
    c.spill._seen.append((c.spill._seen[-1][0] + 60, 15.0, -2500.0))
    reserve = c._batt_reserve({**f, "grid": -2400.0}, "normal")
    assert reserve == 15.0
    d = decide(f, {**st, "batt_sun_w": reserve}, True, False, 20, False)
    assert d["charge"] and d["why"] == "sun"


def test_the_bms_limit_lowers_what_is_kept():
    st = {"sensor.bms_charge_current_limit": {"state": "20", "attributes": {"unit_of_measurement": "A"}}}
    assert _ctl(states=st)._batt_reserve({**SELLING, "grid_measured": False, "soc": 95}, "normal") == 1000.0


def test_charge_now_is_not_charging_on_the_sun():
    f = {"pv": 6000.0, "house": 1000.0, "battery": 0.0, "plug": True}
    d = decide(f, {"charger_kw": 1.6, "onoff": True, "ev_follow_sun": True}, False, True, 10, False)
    assert d["charge"] and d["why"] == "manual" and not d["sun"]


def test_a_cloud_is_bridged_a_sunset_is_not():
    c = _ctl()
    c.SHORT_S = 300
    short = {"pv": 3000.0, "house": 1500.0, "battery": 0.0, "plug": True}  # 1.5 kW for a 1.6 kW switch
    st = {"charger_kw": 1.6, "onoff": True, "ev_follow_sun": True, "ev_mode": "solar"}
    d = decide(short, st, False, False, 10, c._short_ok("car"))
    assert d["charge"] and d["short"]
    c._short_seen("car", d)
    assert c._short_ok("car")
    c._short_since["car"] -= 301
    assert not decide(short, st, False, False, 10, c._short_ok("car"))["charge"]  # 5 minutes short: stopped
