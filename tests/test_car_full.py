"""Charge until full (carfull.py): a car whose level Home Assistant can't see (an extra Easee's car) is charged until it
stops by itself - planned on what it usually takes to get full, learned from full charges only."""

import json
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from energy_pilot import carfull, chargers
from energy_pilot.carfull import FullWatch
from energy_pilot.engine import Engine, Hour

T0 = datetime(2026, 11, 8, 22, tzinfo=ZoneInfo("Europe/Berlin"))
MIN = 60.0


def _charge(w: FullWatch, part="car2", k="chg:x", kwh=30.0, end_w=0.0, status=(), allowed=True, t0=0.0, minutes=20):
    """A charge: plugged in, takes kwh, then end_w for minutes while allowed. Returns whether it was seen full."""
    w.see(part, k, True, 7000, kwh, [], allowed, t0)
    got = False
    for m in range(minutes + 1):
        got |= w.see(part, k, True, end_w, kwh, list(status), allowed, t0 + 60 + m * MIN)
    return got


# ---------- learning: full charges only ----------

def test_full_by_no_power_while_charging_is_learned():
    w = FullWatch({})
    assert _charge(w, kwh=31.4)
    assert w.seen["chg:x"] == [31.4] and w.is_full("car2")


def test_not_full_before_15_minutes():
    w = FullWatch({})
    assert not _charge(w, minutes=10)
    assert not w.seen.get("chg:x") and not w.is_full("car2")


def test_stopped_by_energy_pilot_is_not_learned():
    w = FullWatch({})
    assert not _charge(w, allowed=False, minutes=40)
    assert not w.seen.get("chg:x")


def test_shadow_waits_for_the_chargers_own_word():
    w = FullWatch({})
    assert not _charge(w, allowed=None, minutes=40)  # nothing taken, but nobody can tell it was allowed
    assert _charge(w, allowed=None, status=("completed",), minutes=1)  # Easee: "completed"
    assert w.seen["chg:x"] == [30.0]


def test_unplugged_is_not_learned():
    w = FullWatch({})
    w.see("car2", "chg:x", True, 7000, 12.0, [], True, 0)
    w.see("car2", "chg:x", True, 7000, 18.0, [], True, 600)
    w.see("car2", "chg:x", False, 0, 18.0, [], True, 660)  # taken out while charging
    assert not w.seen.get("chg:x") and not w.is_full("car2")


def test_ocpp_suspended_ev_counts_as_nothing_taken():
    w = FullWatch({})
    assert _charge(w, end_w=900, status=("SuspendedEV",))  # (a meter that lags: the status says the car stopped)


def test_a_car_that_takes_nothing_from_the_start_is_not_full():
    w = FullWatch({})
    for m in range(40):
        w.see("car2", "chg:x", True, 0, 0.0, [], True, m * MIN)
    assert not w.is_full("car2")  # it keeps its hours: maybe the charger, not the car


def test_full_twice_in_one_plug_in_counts_once():
    w = FullWatch({})
    _charge(w, kwh=20)
    w.see("car2", "chg:x", True, 5000, 24.0, [], True, 5000)  # woke and took more
    assert not w.is_full("car2")
    _charge(w, kwh=26, t0=6000)
    assert w.seen["chg:x"] == [26.0]


# ---------- typical: median, default ----------

def test_median_of_the_last_ten():
    w = FullWatch({"car_full_kwh": {"k": [5.0, 5.0, 5.0, 30, 31, 32, 33, 34, 35, 36, 37, 38]}})
    assert w.typical("k") == 33.5  # the last 10 (one 5 among them) - the median shrugs it off
    w.see("p", "k", False, 0, 0, [], True, 0)
    _charge(w, "p", "k", kwh=50)
    assert len(w.seen["k"]) == 10 and w.seen["k"][-1] == 50.0


def test_default_until_two_are_learned():
    w = FullWatch({"car_full_kwh": {"k": [20.0]}})
    assert w.typical("k") is None
    assert w.goal("k", None) == 44.0  # 40 kWh x 1.1
    assert w.goal("k", 30) == 30.0  # a smaller car: its size (never above it)
    w.seen["k"].append(30.0)
    assert w.typical("k") == 25.0 and w.goal("k", None) == 27.5


# ---------- need() with Full on and off ----------

def test_need_with_full_on_and_off():
    c = {"need_kwh": 20, "need_full": True}
    assert chargers.need(c, {"session_kwh": 5}) == 15.0  # off (no full_left): "at most" as before
    assert chargers.need(c, {"session_kwh": 5}, full_left=39.0) == 39.0
    assert chargers.need(c, {"session_kwh": 5}, full_left=-2) == 0.0
    assert round(chargers.need({**c, "car_kwh": 18}, {"soc": 30.0}, full_left=39.0), 1) == 10.0  # a known level wins


def _engine(settings):
    eng = Engine.__new__(Engine)
    eng.ov = SimpleNamespace(settings=settings, role=lambda r: None)
    eng.quiet_hours = lambda w: []
    return eng


def test_plan_with_full_on_picks_the_cheapest_hours_before_ready():
    # 22:00 … 07:00: the two cheapest hours before the 06:00 ready time - not the cheaper ones after it
    prices = [0.30, 0.30, 0.10, 0.12, 0.30, 0.30, 0.30, 0.30, 0.05, 0.05]
    hours = [Hour(T0 + timedelta(hours=i), p, 0.0, 1.0, 0.0) for i, p in enumerate(prices)]
    conf = {"power": "sensor.p", "plug": "binary_sensor.plug", "charger_kw": 11, "need_kwh": 5, "need_full": True, "ready": "06:00"}
    eng = _engine({"chargers": [conf]})
    w = eng.full_watch()
    w.seen["chg:sensor.p"] = [18.0, 20.0]  # typical 19 -> 20.9 kWh: two hours at 11 kW
    out = Engine._more_cars(eng, hours, T0, {"cars": [{"plug": True, "session_kwh": 0}]}, None, 60)
    assert out[0]["need_kwh"] == 20.9
    assert sorted(datetime.fromisoformat(t) for t in out[0]["hours"]) == [hours[2].start, hours[3].start]
    conf["need_full"] = False
    out = Engine._more_cars(eng, hours, T0, {"cars": [{"plug": True, "session_kwh": 0}]}, None, 60)
    assert out[0]["need_kwh"] == 5.0  # off: the kWh field again


def test_full_seen_frees_the_hours_until_unplugged():
    hours = [Hour(T0 + timedelta(hours=i), 0.1, 0.0, 1.0, 0.0) for i in range(10)]
    conf = {"power": "sensor.p", "plug": "binary_sensor.plug", "charger_kw": 11, "need_full": True}
    eng = _engine({"chargers": [conf]})
    w = eng.full_watch()
    _charge(w, "car2", "chg:sensor.p", kwh=12)
    out = Engine._more_cars(eng, hours, T0, {"cars": [{"plug": True, "session_kwh": 12}]}, None, 60)
    assert out[0]["need_kwh"] == 0.0 and out[0]["hours"] == []
    w.see("car2", "chg:sensor.p", False, 0, 0, [], None, 9999)  # unplugged: the next plug-in is planned again
    out = Engine._more_cars(eng, hours, T0, {"cars": [{"plug": True, "session_kwh": 0}]}, None, 60)
    assert out[0]["need_kwh"] == 44.0 and out[0]["hours"]  # one learned: still the default 40 x 1.1


def test_charge_now_unchanged_when_full():
    hours = [Hour(T0 + timedelta(hours=i), 0.1, 0.0, 1.0, 0.0) for i in range(10)]
    conf = {"power": "sensor.p", "charger_kw": 11, "need_full": True, "now": True}
    eng = _engine({"chargers": [conf]})
    eng.full_watch().now_full["car2"] = "chg:sensor.p"
    out = Engine._more_cars(eng, hours, T0, {"cars": [{"plug": True, "session_kwh": 12}]}, None, 60)
    assert out[0]["need_kwh"] == 0.0  # the plan has nothing for it - "charge now" still charges (carspeed.decide)
    from energy_pilot.carspeed import decide

    d = decide({"plug": True, "ev": 0.0, "pv": 0.0, "house": 500.0, "grid": 500.0}, {"charger_kw": 11}, False, True, 0.0, False)
    assert d["charge"]


def test_main_charger_full_need():
    st = {"ev_need_full": True, "ev_battery_kwh": 30}
    eng = _engine(st)
    assert eng.full_left("car", None, 4.0) == 26.0  # 40 -> the car's 30 kWh, x 1.1 but never above 30, less 4
    st["ev_need_full"] = False
    assert eng.full_left("car", None, 4.0) is None


def test_key_follows_the_car_in_a_car_list():
    st = {"cars": [{"id": "a1", "name": "ID.3", "need_full": True}]}
    assert carfull.key(st, "car2", {"power": "sensor.p"}) == "car:a1"
    assert carfull.wanted(st, "car2", {"need_full": False})
    assert carfull.key({}, "car2", {"power": "sensor.p"}) == "chg:sensor.p"


def test_allowed_from_the_controller():
    ctl = SimpleNamespace(mode=lambda p: "control", last={"car2": {"intent": "charge"}, "car3": {"intent": "stop"}})
    assert carfull.allowed(ctl, "car2") is True and carfull.allowed(ctl, "car3") is False
    assert carfull.allowed(SimpleNamespace(mode=lambda p: "shadow", last={}), "car2") is None


def test_watch_all_marks_and_learns():
    conf = {"power": "sensor.p", "plug": "sensor.easee_status", "need_full": True}
    st = {"chargers": [conf]}
    eng = _engine(st)
    ov = SimpleNamespace(settings=st, role=lambda r: None)
    ctl = SimpleNamespace(mode=lambda p: "shadow", last={}, entities={})
    states = {"sensor.easee_status": {"state": "completed"}}
    f = {"cars": [{"plug": True, "power": 0.0, "session_kwh": 27.5}]}
    assert carfull.watch_all(eng, ctl, ov, states, f, {}, None, None, 0.0)
    assert eng.full_watch().seen["chg:sensor.p"] == [27.5]


# ---------- the setting is saved ----------

def _overview(tmp_path, settings):
    from energy_pilot.overview import Overview

    ov = Overview.__new__(Overview)
    ov.settings, ov.file = settings, str(tmp_path / "settings.json")
    ov.ha = SimpleNamespace(config={"time_zone": "Europe/Copenhagen"})
    return ov


def test_setting_persisted_through_the_whitelist(tmp_path):
    ov = _overview(tmp_path, {})
    ov.save({"ev_need_full": True, "chargers": [{"power": "sensor.p", "need_full": True}]}, source="app")
    saved = json.loads((tmp_path / "settings.json").read_text())
    assert saved["ev_need_full"] is True and saved["chargers"][0]["need_full"] is True


def test_card_shows_full():
    from pathlib import Path

    from energy_pilot import overview

    page = (Path(overview.__file__).parent / "frontend" / "index.html").read_text(encoding="utf-8")
    assert "Fuld · plejer ca. {x} kWh" in page and "Fuld · lærer endnu" in page and 'data-chgfull="${i}"' in page
    assert 'data-ev="full"' in page and "[data-ev=full]" in page
