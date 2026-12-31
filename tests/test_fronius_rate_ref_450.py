"""#450: a Fronius GEN24 takes its battery % limits of its own WChaMax ("Battery power limit reference", 40960 W
seen) - not of the battery power typed in the app. 51 % of 9 kW let the battery charge at its full ~8 kW."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from energy_pilot import adapters
from energy_pilot import control as C
from energy_pilot.engine import Battery

P = adapters.PROFILES["fronius"]
EN = ["number.gen24_battery_charge_power_limit", "number.gen24_battery_discharge_power_limit",
      "switch.gen24_battery_charge_power_limiting", "switch.gen24_battery_discharge_power_limiting",
      "switch.gen24_battery_grid_charging"]
REF = "sensor.gen24_battery_power_limit_reference"


def _st(v, unit="W"):
    return {"state": str(v), "attributes": {"unit_of_measurement": unit}}


def test_the_reference_is_read_in_w_or_kw_and_absurd_values_are_ignored():
    assert adapters.rate_ref_w(_st(40960)) == 40960
    assert adapters.rate_ref_w(_st(10.24, "kW")) == 10240
    for bad in (_st(500), _st(250000), _st("unavailable"), None, {}):
        assert adapters.rate_ref_w(bad) is None


def test_the_rate_against_the_reference():
    assert adapters.ref_rate(4.6, 40960) == 11
    assert adapters.ref_rate(0.1, 40960) == 1  # never 0 while it should charge
    assert adapters.ref_rate(0, 40960) == 0
    assert adapters.ref_rate(60, 40960) == 100


def test_found_by_id_and_by_translation_key():
    assert adapters.hit(P["rate_ref"], REF)
    da = "sensor.amt7_referenceeffekt_for_batteriets_effektgraense"
    adapters.ALIASES = {da: adapters.alias_for(da, "battery_power_limit_reference")}
    try:
        assert adapters.hit(P["rate_ref"], da)
        assert not adapters.hit(P["rate_ref"], "sensor.amt7_ac_power_limit_reference")
    finally:
        adapters.ALIASES = {}


def _ctl(action, states):
    t0 = datetime.now(timezone.utc) - timedelta(minutes=5)
    steps = [{"t": (t0 + timedelta(minutes=15 * i)).isoformat(), "action": action, "soc": s, "grid": 1.0}
             for i, s in enumerate([20, 30, 40, 50] if action == "charge_grid" else [50, 45, 40, 35])]
    steps.append({"t": (t0 + timedelta(minutes=60)).isoformat(), "action": "hold", "soc": steps[-1]["soc"], "grid": 0.2})
    c = C.Controller.__new__(C.Controller)
    bat = Battery(capacity_kwh=36, max_charge_kw=9, max_discharge_kw=9, min_soc=10)
    c.engine = SimpleNamespace(result={"battery": {"steps": steps, "slot_min": 15, "target": steps[-1]["soc"]}},
                               settings=lambda: bat, ev_in_house=lambda: False)
    c.ov = SimpleNamespace(flow=lambda: {"soc": 15 if action == "charge_grid" else 55, "house": 200, "pv": 0, "ev": 0},
                           settings={"inverter_profile": "fronius"}, sell_sun=lambda: False, ev=lambda: None)
    c.ha = SimpleNamespace(config={"time_zone": "UTC"}, states=states)
    c.car_why = ""
    c.bat_parts = lambda: []
    return c


def _send(c, intent):
    b = c.intents()["battery"]
    assert b["intent"] == intent
    calls = adapters.resolve(P[intent], EN, b["ctx"])
    return b["ctx"], {x["data"]["entity_id"]: float(x["data"]["value"]) for x in calls if x["domain"] == "number"}


def test_charge_and_export_rate_of_the_reference():
    ctx, v = _send(_ctl("charge_grid", {REF: _st(40960)}), "charge")
    assert ctx["rate_ref_w"] == 40960
    assert ctx["rate"] == adapters.ref_rate(ctx["power_kw"], 40960) <= 22  # 9 kW at most of 40.96 kW
    assert v["number.gen24_battery_discharge_power_limit"] == -ctx["rate"]
    plain, _ = _send(_ctl("charge_grid", {}), "charge")
    assert "rate_ref_w" not in plain and plain["rate"] == round(100 * plain["power_kw"] / 9)
    assert plain["rate"] > ctx["rate"]


def test_export_rate_of_the_reference():
    ctx, v = _send(_ctl("export", {REF: _st(40960)}), "export")
    assert ctx["rate_ref_w"] == 40960 and ctx["rate"] == adapters.ref_rate(ctx["power_kw"], 40960)
    assert v["number.gen24_battery_charge_power_limit"] == -ctx["rate"]
    assert v["number.gen24_battery_discharge_power_limit"] == 100
    plain, _ = _send(_ctl("export", {}), "export")
    assert plain["rate"] == round(100 * plain["power_kw"] / 9) > ctx["rate"]


def test_the_reports_numbers():
    # 4.6 kW: 51 % of the 9 kW typed in the app, but 11 % of the inverter's 40960 W
    assert round(100 * 4.6 / 9) == 51 and adapters.ref_rate(4.6, 40960) == 11
