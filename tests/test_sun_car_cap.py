""""Car first" with a charger in its own surplus mode (a Zappi on Eco+, "own_sun"): it starts only on export it sees,
so the house battery may charge only with what is over the car's least while there is sun enough for the car
(report 20261227-68f394: the battery took the whole 2.4 kW, the car stayed at 0 W)."""
from energy_pilot import adapters

from test_import_limit_live import _ctl


def _c(profile="sigen_mqtt", pv=3500, house=600, ev_w=0.0, soc=57, target=80, style="car_first", ev_mode="solar", plug=True,
       action="normal"):
    c = _ctl(house, limit=None)
    c.engine.result = {"battery": {"steps": [{"t": "2026-12-27T12:00:00+00:00", "action": action, "soc": 40, "grid": 0.0}],
                                   "slot_min": 60, "target": 40}}
    c.ov.flow = lambda: {"soc": 37, "house": house, "pv": pv, "ev": ev_w, "plug": plug}
    c.ov.settings = {"inverter_profile": profile, "style": style, "ev_mode": ev_mode, "charger_kw": 7.4}
    c.ov.ev = lambda: {"soc": soc, "target": target}
    c.mode = lambda part: "control" if part == "car" else "control"
    c.onoff = lambda part: True  # as a Zappi is (#468)
    c.min_amps = lambda part: 6
    c.platforms, c.entities = {"car": "myenergi"}, {"car": ["select.zappi_charge_mode"]}
    return c


def _battery(c, monkeypatch, now=0.0):
    monkeypatch.setattr(adapters, "charger_sun", lambda p, e: [{"x": 1}])
    c._sun_to_car = lambda f: False
    cap = c._sun_car_cap
    c._sun_car_cap = lambda f, intent, _c=cap: _c(f, intent, now=now)
    ev = c.ov.ev
    want = c._sun_car_cap(c.ov.flow(), "normal")
    c.ov.ev = lambda: None  # the car's own part is left out here
    c._sun_car_cap = lambda f, intent: want if intent in ("normal", "hold") else None
    b = c.intents()["battery"]
    c.ov.ev = ev
    return b, want


def test_enough_sun_caps_the_battery_to_what_is_over(monkeypatch):
    b, cap = _battery(_c(), monkeypatch)
    # 3500 - 600 = 2900 surplus, the car's least 6 A x 230 V = 1380, margin 300: 1220 -> 1200 W
    assert cap == 1200 and b["ctx"]["max_charge_w"] == 1200 and b["ctx"]["max_charge_kw"] == 1.2 and b["ctx"]["sun_car"]
    assert b["intent"] == "normal"  # not turned into a hold: only the limit is lower


def test_weak_sun_or_a_full_car_leaves_the_battery_as_before(monkeypatch):
    for kw in ({"pv": 2100}, {"soc": 80}, {"plug": False}, {"style": "cheapest"}, {"ev_mode": "cheapest"}):
        b, cap = _battery(_c(**kw), monkeypatch)
        assert cap is None and b["ctx"]["max_charge_w"] == 5000 and not b["ctx"].get("sun_car"), kw


def test_a_profile_without_a_charge_limit_is_untouched(monkeypatch):
    b, cap = _battery(_c(profile="growatt"), monkeypatch)
    assert cap is None and not b["ctx"].get("sun_car")


def test_no_flapping_and_the_sun_back_when_the_car_takes_nothing(monkeypatch):
    monkeypatch.setattr(adapters, "charger_sun", lambda p, e: [{"x": 1}])
    c = _c(pv=2200)  # surplus 1600: above the least (1380), under least + margin (1680) to begin
    f = c.ov.flow()
    assert c._sun_car_cap(f, "normal", now=0) is None  # not yet: under least + margin to begin
    on = {**f, "pv": 2700}
    assert c._sun_car_cap(on, "normal", now=0) is not None
    assert c._sun_car_cap(f, "normal", now=60) is not None  # a little less sun: stays on
    assert c._sun_car_cap(on, "normal", now=1000) is None  # 15 minutes and the car took nothing: the sun back
    assert c._sun_car_cap(on, "normal", now=2000) is None  # for an hour
    assert c._sun_car_cap({**on, "ev": 1500}, "normal", now=1000 + 3601) is not None


def test_a_planned_grid_charge_is_never_capped(monkeypatch):
    monkeypatch.setattr(adapters, "charger_sun", lambda p, e: [{"x": 1}])
    assert _c()._sun_car_cap(_c().ov.flow(), "charge", now=0) is None
