"""#114: a car on a charger Energy Pilot doesn't control (Clever) - the battery holds instead of emptying into it."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from energy_pilot import control as C
from energy_pilot.engine import Battery

T0 = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()


def _ctl(ev, pv=0, car_mode="shadow", role="sensor.clever_lader_forbrug"):
    c = C.Controller.__new__(C.Controller)
    bat = Battery(capacity_kwh=10, max_charge_kw=5, max_discharge_kw=5, min_soc=10)
    c.engine = SimpleNamespace(result={"battery": {"steps": [{"t": T0, "action": "discharge", "soc": 40, "grid": 0.0}],
                                                   "slot_min": 60, "target": 40}}, settings=lambda: bat, ev_in_house=lambda: True)
    c.ov = SimpleNamespace(flow=lambda: {"soc": 50, "house": 600, "pv": pv, "ev": ev}, settings={"inverter_profile": "huawei_solar"},
                           sell_sun=lambda: False, ev=lambda: None, role=lambda r: role if r == "ev_power" else None)
    c.ha = SimpleNamespace(config={"time_zone": "UTC"})
    c.car_why = ""
    c.bat_parts = lambda: []
    c.mode = lambda part: car_mode
    return c


def test_holds_while_a_foreign_car_charges():
    c = _ctl(11000)
    assert c.intents()["battery"]["intent"] == "hold" and c.car_hold


def test_normal_without_a_car():
    c = _ctl(0)
    assert c.intents()["battery"]["intent"] == "normal" and not c.car_hold


def test_not_when_energy_pilot_drives_the_car():
    assert _ctl(11000, car_mode="control").intents()["battery"]["intent"] == "normal"


def test_not_when_the_sun_covers_it():
    assert _ctl(3000, pv=5000).intents()["battery"]["intent"] == "normal"


def test_not_without_a_car_meter():
    assert _ctl(11000, role=None).intents()["battery"]["intent"] == "normal"


def test_keeps_holding_down_to_half_a_kilowatt():
    c = _ctl(800)
    assert c.intents()["battery"]["intent"] == "normal"  # below 1 kW: not started
    c.car_hold = True
    assert c.intents()["battery"]["intent"] == "hold"  # already holding: on down to 0.5 kW
    c2 = _ctl(400)
    c2.car_hold = True
    assert c2.intents()["battery"]["intent"] == "normal"


def test_a_controlled_second_charger_is_not_foreign():
    c = _ctl(7000)
    c.ov.flow = lambda: {"soc": 50, "house": 600, "pv": 0, "ev": 7000, "cars": [{"power": 7000}]}
    c.mode = lambda part: "control" if part == "car2" else "shadow"
    assert c.intents()["battery"]["intent"] == "normal"
    c.mode = lambda part: "shadow"
    assert c.intents()["battery"]["intent"] == "hold"


def test_holds_with_no_plan_when_the_battery_level_is_gone():
    # #213: the battery's level sensor went unavailable, so no plan - the Octopus car still mustn't empty the battery
    c = _ctl(7600)
    c.engine.result = {}
    c.ov.flow = lambda: {"soc": None, "house": 100, "pv": 160, "ev": 7600}
    assert c.intents()["battery"]["intent"] == "hold" and c.car_hold
    c.ov.flow = lambda: {"soc": None, "house": 400, "pv": 160, "ev": 3}
    c.car_hold = False
    assert "battery" not in c.intents() or c.intents()["battery"]["intent"] == "normal"


def test_victron_covers_only_the_house_while_the_car_charges_259():
    """#259: a battery whose discharge can be limited (Victron's inverter power limit) covers the house, not the car."""
    c = _ctl(7400)
    c.ov.settings = {"inverter_profile": "victron_ha", "car_not_battery": True}
    w = c.intents()["battery"]
    assert w["intent"] == "normal" and not c.car_hold and c.car_house_only
    assert w["ctx"]["max_power_w"] == 800  # 600 W house + a little margin, in 100 W steps


def test_a_house_that_still_has_the_car_in_it_is_capped_without_it_437():
    """#437: the house sensor had the car in it (not found as such): 11.8 kW house with a 9.8 kW car - the cap gave the
    battery 10 kW for the car. A house as big as the charging car: the car is taken off, the safe side."""
    c = _ctl(9800)
    c.ov.settings = {"inverter_profile": "victron_ha", "car_not_battery": True}
    c.ov.flow = lambda: {"soc": 50, "house": 11800, "pv": 0, "ev": 9800}
    w = c.intents()["battery"]
    assert c.car_house_only and w["ctx"]["max_power_w"] == 2200  # 2000 W house + margin, not 11.9 kW
