"""#179: a Deye below its minimum (24 % -> 9 %) was planned and ordered as if at the minimum, and held with the grid's
charging off - nothing refilled it. Now it is charged back from the grid to just above the minimum."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from energy_pilot import control as C
from energy_pilot.engine import Battery

T0 = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()


def _ctl(soc, grid_charge=True, action="hold", grid=0.5, batt=-165.0):
    c = C.Controller.__new__(C.Controller)
    bat = Battery(capacity_kwh=21, max_charge_kw=10, max_discharge_kw=10, min_soc=20, grid_charge=grid_charge)
    c.engine = SimpleNamespace(result={"battery": {"steps": [{"t": T0, "action": action, "soc": 20, "grid": grid}],
                                                   "slot_min": 15, "target": 20}}, settings=lambda: bat, ev_in_house=lambda: True)
    c.ov = SimpleNamespace(flow=lambda: {"soc": soc, "house": 600, "pv": 0, "ev": 0, "battery": batt}, settings={"inverter_profile": "solarman"},
                           sell_sun=lambda: False, ev=lambda: None, role=lambda r: None)
    c.ha = SimpleNamespace(config={"time_zone": "UTC"}, states={})
    c.car_why = ""
    c.bat_parts = lambda: []
    c.mode = lambda part: "control"
    return c


def test_charged_back_when_well_below_the_minimum():
    c = _ctl(10)
    out = c.intents()["battery"]
    assert out["intent"] == "charge" and out["ctx"]["target"] == 22 and c.floor_fill


def test_not_just_below_and_not_without_grid_charging():
    assert _ctl(19).intents()["battery"]["intent"] != "charge"
    assert _ctl(10, grid_charge=False).intents()["battery"]["intent"] != "charge"


def test_on_until_one_above_then_back_to_the_plan():
    c = _ctl(10)
    c.intents()
    c.ov.flow = lambda: {"soc": 20, "house": 600, "pv": 0, "ev": 0, "battery": 3000}
    assert c.intents()["battery"]["intent"] == "charge"  # still under 21: on, though it now charges
    c.ov.flow = lambda: {"soc": 21, "house": 600, "pv": 0, "ev": 0, "battery": 3000}
    assert c.intents()["battery"]["intent"] != "charge" and not c.floor_fill


def test_not_while_the_sun_fills_it():
    assert _ctl(10, batt=1500).intents()["battery"]["intent"] != "charge"


def test_a_weekday_is_never_a_fix():
    assert not C.safe_shared_fix("hold", "Week", "Week -Wednesday")  # also an old stored one stops being used
    assert C.safe_shared_fix("hold", "Selling first", "Zero export to load")
