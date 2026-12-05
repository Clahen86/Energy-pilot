"""How long the battery lasts, and the storm watch: full before the storm (in the cheap hours), kept high during it."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from energy_pilot import runtime, storm
from energy_pilot.engine import Battery, Hour, plan_battery

T0 = datetime(2026, 11, 15, 20, 0, tzinfo=timezone.utc)


def _plan(house=1.0, sun=0.0, n=24, soc=None):
    return {"hours": [{"t": (T0 + timedelta(hours=i)).isoformat(), "house": house, "sun": sun, "soc": (soc[i] if soc else 50), "charge": bool(soc and i in (6, 7))}
                      for i in range(n)]}


def test_lasts_until():
    # 10 kWh, 60 % now, 10 % lowest: 5 kWh at 1 kW = 5 hours
    r = runtime.compute(_plan(), {"soc": 60, "house": 1000}, 10, 10, T0)
    assert datetime.fromisoformat(r["until"]) == T0 + timedelta(hours=5)
    assert r["kwh"] == 6.0 and round(r["hours"], 1) == 5.0


def test_sun_lasts_beyond():
    r = runtime.compute(_plan(house=0.5, sun=1.0), {"soc": 50, "house": 500}, 10, 10, T0)
    assert r["until"] is None and r["beyond"]


def test_low_full_cheap_from_the_plan():
    socs = [60, 50, 40, 30, 25, 20, 40, 70, 96] + [96] * 15
    r = runtime.compute(_plan(soc=socs), {"soc": 60, "house": 1000}, 10, 10, T0)
    assert r["low"]["soc"] == 20 and r["full"] == (T0 + timedelta(hours=8)).isoformat()
    assert r["cheap"] == {"from": (T0 + timedelta(hours=6)).isoformat(), "to": (T0 + timedelta(hours=8)).isoformat()}


def test_storm_found_in_the_forecast():
    w = SimpleNamespace(hours={T0 + timedelta(hours=i): {"gust": 100 if 10 <= i <= 13 else 30, "code": 3} for i in range(40)})
    st = storm.find(w, T0, {"storm_gust": 25})
    assert st["from"] == (T0 + timedelta(hours=10)).isoformat() and st["to"] == (T0 + timedelta(hours=14)).isoformat()
    assert st["kind"] == "wind" and st["gust"] == 27.8
    assert storm.find(w, T0, {"storm_gust": 30}) is None


def _w(states, reg=None):
    return storm._warning(states, reg)


def test_warnings_from_the_weather_services():
    # Meteoalarm (Europe): orange wind - yes; yellow - no
    assert _w({"binary_sensor.meteoalarm": {"state": "on", "attributes": {"awareness_level": "3; orange; Severe", "awareness_type": "1; Wind", "event": "Orange wind warning"}}})
    assert not _w({"binary_sensor.meteoalarm": {"state": "on", "attributes": {"awareness_level": "2; yellow; Moderate", "awareness_type": "1; Wind"}}})
    # DWD (DE): level 3, storm
    dwd = {"sensor.berlin_current_warning_level": {"state": "3", "attributes": {"warning_1_name": "ORKANARTIGE BÖEN", "warning_1_type": 1}}}
    assert _w(dwd, {"sensor.berlin_current_warning_level": {"platform": "dwd_weather_warnings"}})["source"] == "dwd_weather_warnings"
    assert not _w({"sensor.berlin_current_warning_level": {"state": "1", "attributes": {"warning_1_name": "WINDBÖEN", "warning_1_type": 1}}})
    # Météo-France: Vent violent orange
    assert _w({"sensor.29_weather_alert": {"state": "Orange", "attributes": {"Vent violent": "Orange", "Pluie-inondation": "Vert"}}})
    assert not _w({"sensor.29_weather_alert": {"state": "Jaune", "attributes": {"Vent violent": "Jaune"}}})
    # NWS Alerts (US)
    assert _w({"sensor.nws_alerts": {"state": "1", "attributes": {"Alerts": [{"Event": "High Wind Warning", "Severity": "Severe", "Onset": "2026-11-16T03:00:00-05:00"}]}}})
    assert not _w({"sensor.nws_alerts": {"state": "1", "attributes": {"Alerts": [{"Event": "Wind Advisory", "Severity": "Minor"}]}}})
    # BOM (AU), Environment Canada, MET (NO)
    assert _w({"sensor.sydney_warnings": {"state": "1", "attributes": {"warnings": [{"short_title": "Severe Thunderstorm Warning", "warning_group_type": "major"}]}}})
    assert _w({"sensor.ottawa_warnings": {"state": "1", "attributes": {"alert_1": "Wind warning in effect"}}}, {"sensor.ottawa_warnings": {"platform": "environment_canada"}})
    assert _w({"sensor.met_alerts": {"state": "3", "attributes": {"awareness_level": "3; orange; Moderate", "event": "Kuling", "title": "Kraftige vindkast"}}})
    # GDACS (the whole world): a red cyclone 250 km away
    assert _w({"geo_location.cyclone_x": {"state": "250", "attributes": {"event_type": "Tropical Cyclone", "alert_level": "Red"}}}, {"geo_location.cyclone_x": {"platform": "gdacs"}})
    assert not _w({"geo_location.cyclone_x": {"state": "2500", "attributes": {"event_type": "Tropical Cyclone", "alert_level": "Red"}}}, {"geo_location.cyclone_x": {"platform": "gdacs"}})
    # never a sensor that isn't a warning
    assert not _w({"sensor.wind_speed": {"state": "30", "attributes": {"unit_of_measurement": "m/s"}}})


def test_warning_starts_when_it_says():
    states = {"sensor.nws_alerts": {"state": "1", "attributes": {"Alerts": [{"Event": "Hurricane Warning", "Onset": (T0 + timedelta(hours=6)).isoformat()}]}}}
    st = storm.find(SimpleNamespace(hours={}), T0, {}, states)
    assert st["kind"] == "warning" and datetime.fromisoformat(st["from"]) == T0 + timedelta(hours=6)


def test_thunder_and_warning():
    w = SimpleNamespace(hours={T0 + timedelta(hours=3): {"gust": 20, "code": 95}})
    assert storm.find(w, T0, {})["kind"] == "thunder"
    states = {"binary_sensor.meteoalarm": {"state": "on", "attributes": {"awareness_level": "3; orange; Severe", "event": "Wind warning"}}}
    assert storm.find(SimpleNamespace(hours={}), T0, {}, states)["kind"] == "warning"


def test_storm_fills_in_the_cheap_hours_and_holds():
    st = {"from": (T0 + timedelta(hours=8)).isoformat(), "to": (T0 + timedelta(hours=11)).isoformat()}
    at = storm.targets(st, {})
    assert at[0] == (T0 + timedelta(hours=8), 100.0) and all(s == 80.0 for _t, s in at[1:])
    prices = [2.0, 2.0, 0.5, 0.5, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0]
    hours = [Hour(T0 + timedelta(hours=i), p, 0.0, 0.5, 0.0) for i, p in enumerate(prices)]
    b = Battery(capacity_kwh=10, max_charge_kw=5, max_discharge_kw=5, min_soc=10, grid_max_soc=100, efficiency=1.0, at=at)
    p = plan_battery(hours, 30, b)
    assert p.steps[7].soc_end >= 99  # full when the storm comes
    assert all(s.soc_end >= 79 for s in p.steps[8:11])  # kept high during it
    charged = [i for i, s in enumerate(p.steps) if s.action == "charge_grid"]
    assert 2 in charged and 3 in charged  # the cheap hours are used


def test_lasts_until_is_steady_when_empty_and_in_ten_minute_steps():
    from energy_pilot.overview import Overview
    o = Overview.__new__(Overview)
    a = {"empty": True, "until": T0.isoformat(), "hours": 0.0, "house_kw": 0.734}
    o._steady_until(a, T0)
    b = {"empty": True, "until": (T0 + timedelta(seconds=15)).isoformat(), "hours": 0.0, "house_kw": 0.721}
    o._steady_until(b, T0 + timedelta(seconds=15))
    assert a["until"] == b["until"] and a["house_kw"] == b["house_kw"] == 0.7
    c = {"empty": False, "until": (T0 + timedelta(hours=3, minutes=17, seconds=4)).isoformat(), "hours": 3.28}
    o._steady_until(c, T0)
    assert datetime.fromisoformat(c["until"]) == T0 + timedelta(hours=3, minutes=10) and c["hours"] == 3.2
    assert o._empty_since is None


def test_an_onoff_charger_keeps_its_minimum_on_and_off_time():
    from energy_pilot.control import Controller
    c = Controller.__new__(Controller)
    on = {"charge": True, "current": 10, "sun": True, "why": "sun"}
    off = {"charge": False, "current": 10, "sun": False, "why": "waiting"}
    assert c._dwell("car", True, dict(on), 0)["charge"]
    assert c._dwell("car", True, dict(off), 1)["charge"]  # 1 s since start: still on
    assert c._dwell("car", True, dict(off), 300)["why"] == "min_on"
    assert not c._dwell("car", True, dict(off, why="fuse"), 301)["charge"]  # the fuse stops at once
    assert not c._dwell("car", True, dict(on), 400)["charge"]  # stopped 99 s ago: stays off
    assert c._dwell("car", True, dict(on, why="manual"), 402)["charge"]  # "Charge now" goes at once
    assert c._dwell("car", True, dict(off), 402 + 600)["why"] == "min_on"  # 10 min on: still on
    assert not c._dwell("car", True, dict(off), 402 + 900)["charge"]  # 15 min: may stop
    d = Controller.__new__(Controller)
    assert not d._dwell("car", False, dict(off), 1)["charge"]  # a charger that turns down: untouched


def test_today_counts_all_the_charges_of_the_day():
    from energy_pilot.ghost import Ghosts
    g = Ghosts({})
    for i in range(120):  # an hour at 2 kW, half of it from the sun
        g.see("car", T0, True, 2000, 1.0, 30, sun_w=1000, sell=0.2)
    g.see("car", T0, False, 0, 1.0, 30)
    g.see("car", T0, True, 2000, 1.0, 1800)  # a second charge the same day
    t = g.today("car", T0)
    assert t["kwh"] == 3.0 and t["sun"] == 0.33 and t["cost"] == round(1.0 * 1.0 + 1.0 * 0.2 + 1.0 * 1.0, 2)
    assert g.today("car", T0 + timedelta(days=1)) is None


def test_a_hold_that_still_takes_the_sun_is_planned_as_charging():
    # #85: a Sofar whose hold still stores the sun - the plan "sold" the morning sun while the battery filled with it
    hours = [Hour(T0 + timedelta(hours=i), price=0.25, sun=3.0 if 2 <= i <= 6 else 0.0, house=0.5, sell=0.27 if i < 4 else 0.19)
             for i in range(12)]
    base = dict(capacity_kwh=10, max_charge_kw=3, max_discharge_kw=3, min_soc=10, efficiency=0.9)
    free = plan_battery(hours, 30, Battery(**base))
    real = plan_battery(hours, 30, Battery(**base, sun_blockable=False))
    sold = lambda p: [s for s in p.steps if s.action == "hold" and s.grid_kwh < -1.0]
    assert sold(free)  # it can keep the sun out: it sells the dear morning sun
    assert not sold(real)  # it can't: those hours are charging from the sun


def test_a_hold_that_takes_the_sun_is_learned_from_what_happens():
    from energy_pilot.control import Controller
    c = Controller.__new__(Controller)
    c.engine = SimpleNamespace(learning=SimpleNamespace(state={}), settings=lambda: SimpleNamespace(max_soc=100),
                               result={"battery": {"slot_min": 60, "steps": [{"t": datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0).isoformat(), "grid": -2.6}]}})
    c.profile_key = lambda p: "sofar_me"
    hold = {"intent": "hold", "result": "ok"}
    assert c.sun_hold() is None
    for _ in range(14):
        c._watch_sun_hold(hold, {"pv": 3000, "house": 600, "battery": 500, "grid": -1900, "soc": 58})
    assert c.sun_hold() is None  # not long enough yet
    c._watch_sun_hold(hold, {"pv": 3000, "house": 600, "battery": 500, "grid": -1900, "soc": 58})
    assert c.sun_hold() is False
    c._watch_sun_hold(hold, {"pv": 3000, "house": 600, "battery": 500, "grid": -1900, "soc": 99})  # full: says nothing
    assert c.engine.learning.state["sun_hold"]["takes"] == 15
    c.profile_key = lambda p: "solax_modbus"  # another inverter: seen afresh
    assert c.sun_hold() is None
    for _ in range(15):
        c._watch_sun_hold(hold, {"pv": 3000, "house": 600, "battery": 20, "grid": -2400, "soc": 58})
    assert c.sun_hold() is True


def test_a_car_hold_or_a_car_taking_the_sun_teaches_nothing():
    from energy_pilot.control import Controller
    c = Controller.__new__(Controller)
    c.engine = SimpleNamespace(learning=SimpleNamespace(state={}), settings=lambda: SimpleNamespace(max_soc=100),
                               result={"battery": {"slot_min": 60, "steps": [{"t": datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0).isoformat(), "grid": -2.0}]}})
    c.profile_key = lambda p: "x"
    for _ in range(20):
        c._watch_sun_hold({"intent": "hold", "ctx": {"sun_car": True}}, {"pv": 3000, "house": 600, "battery": 500, "grid": -100, "soc": 50})
        c._watch_sun_hold({"intent": "hold"}, {"pv": 2000, "house": 500, "ev": 1500, "battery": 0, "grid": 0, "soc": 50})
    assert c.sun_hold() is None
