"""#334: a Huawei charging through the night jumped 0.5 - 2.5 kW (each quarter-hour's level and its time left) and, at
its target, flapped between charging and holding for 1 % - one steady power over the whole run, and no new charge for a
point or two."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from energy_pilot import control as C
from energy_pilot.engine import Battery

def _t0():
    return datetime.now(timezone.utc) - timedelta(minutes=5)  # built when used: the suite runs for minutes


def _steps(levels, after="hold"):
    T0 = _t0()
    out = [{"t": (T0 + timedelta(minutes=15 * i)).isoformat(), "action": "charge_grid", "soc": s, "grid": 1.0}
           for i, s in enumerate(levels)]
    return out + [{"t": (T0 + timedelta(minutes=15 * len(levels))).isoformat(), "action": after, "soc": levels[-1], "grid": 0.2}]


def _ctl(steps, soc, last=None):
    c = C.Controller.__new__(C.Controller)
    bat = Battery(capacity_kwh=10, max_charge_kw=3.5, max_discharge_kw=3.5, min_soc=10)
    c.engine = SimpleNamespace(result={"battery": {"steps": steps, "slot_min": 15, "target": steps[-1]["soc"]}},
                               settings=lambda: bat, ev_in_house=lambda: False)
    c.ov = SimpleNamespace(flow=lambda: {"soc": soc, "house": 200, "pv": 0, "ev": 0}, settings={"inverter_profile": "victron"},
                           sell_sun=lambda: False, ev=lambda: None)
    c.ha = SimpleNamespace(config={"time_zone": "UTC"})
    c.car_why = ""
    c.bat_parts = lambda: []
    if last:
        c.last = {"battery": {"intent": last}}
    return c


def test_one_steady_power_over_the_run():
    # 8 quarters from 40 % to 80 %: 4 kWh over the 1 h 55 min left - not the first quarter's 5 % in its 10 minutes
    b = _ctl(_steps([45, 52, 55, 62, 65, 72, 75, 80]), 40, "charge").intents()["battery"]
    assert b["intent"] == "charge" and b["ctx"]["power_w"] == 2100


def test_a_point_short_of_the_target_is_not_charged_again():
    assert _ctl(_steps([95, 95]), 94, "hold").intents()["battery"]["intent"] == "hold"
    assert _ctl(_steps([95, 95]), 94, "charge").intents()["battery"]["intent"] == "charge"  # a charge going on ends
    assert _ctl(_steps([95, 95]), 91, "hold").intents()["battery"]["intent"] == "charge"


def test_the_run_ends_where_the_charging_stops():
    assert C.Controller._charge_run(_steps([50, 60])) == (60.0, 0.5)
    assert C.Controller._charge_run([{"t": _t0().isoformat(), "action": "hold", "soc": 50}]) is None
