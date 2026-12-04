"""Two batteries on "normal": while one empties, the other may not fill from it (#103) - whatever the sun sensor says."""
from types import SimpleNamespace

from energy_pilot import control as C


def _ctl():
    c = C.Controller.__new__(C.Controller)
    c.ov = SimpleNamespace(settings={"battery_charge_kw": 5, "batteries": [{"soc": "sensor.b2", "charge_kw": 5, "discharge_kw": 5}]})
    c.max_power_kw = lambda *a, **k: None
    c.bat_parts = lambda: ["bat2"]
    c.bat_info = {}
    return c


def _want(intent="normal"):
    return {"intent": intent, "ctx": {"soc": 50, "min_soc": 10, "power_w": 0, "power_kw": 0, "max_power_w": 10000,
                                       "max_power_kw": 10, "max_charge_w": 10000, "max_charge_kw": 10}}


def _flow(p1, p2, pv=5000, house=1000):
    return {"pv": pv, "house": house, "batteries": [{"soc": 60, "power": p1, "kwh": 32}, {"soc": 40, "power": p2, "kwh": 24}]}


def test_the_other_may_not_charge_while_one_discharges():
    out = _ctl()._share(_want(), _flow(2800, -5000))  # "sun" 5 kW: really the SolarEdge battery
    assert out["battery"]["ctx"]["max_charge_w"] == 0
    assert out["bat2"]["ctx"]["max_charge_w"] > 0  # the one discharging keeps its own limits


def test_both_charge_from_real_sun():
    out = _ctl()._share(_want(), _flow(2000, 1500))
    assert out["battery"]["ctx"]["max_charge_w"] > 0 and out["bat2"]["ctx"]["max_charge_w"] > 0


def test_a_small_discharge_is_not_enough_and_the_limit_doesnt_flap():
    c = _ctl()
    assert c._share(_want(), _flow(500, -200))["battery"]["ctx"]["max_charge_w"] > 0
    assert c._share(_want(), _flow(500, -400))["battery"]["ctx"]["max_charge_w"] == 0
    assert c._share(_want(), _flow(500, -200))["battery"]["ctx"]["max_charge_w"] == 0  # still held under 300 W
    assert c._share(_want(), _flow(500, -100))["battery"]["ctx"]["max_charge_w"] > 0


def test_charging_from_the_grid_is_untouched():
    out = _ctl()._share(_want("charge"), _flow(2000, -3000))
    assert out["battery"]["ctx"]["max_charge_w"] > 0


def test_solaredge_charging_from_the_victron_is_stopped():
    # #106: the SolarEdge charges while the Victron empties - its normal has no charge limit, so it gets its own
    # "normal without charging" (Remote Control, self-consumption, charge limit 0), held at least 15 minutes
    c = _ctl()
    out = c._share(_want(), _flow(800, -4300, pv=0, house=3000))
    assert out["battery"]["ctx"].get("no_charge") is True
    assert not out["bat2"]["ctx"].get("no_charge")
    later = c._share(_want(), _flow(0, 0, pv=0, house=3000))  # the Victron stopped: the mode isn't flipped back at once
    assert later["battery"]["ctx"].get("no_charge") is True


def test_solaredge_profile_has_a_normal_without_charging():
    from energy_pilot.adapters import PROFILES

    steps = PROFILES["solaredge_modbus_multi"]["normal_nocharge"]
    assert any(p.endswith("storage_charge_limit$") and v == "0" for p, _k, v in steps)
    assert any(p.endswith("storage_command_mode$") and v == "Maximize Self Consumption" for p, _k, v in steps)


def _controlled(grid_sensor=True, mode="control"):
    c = _ctl()
    c.ov.settings["control"] = {"battery": mode, "bat2": mode}
    c.ov.role = lambda r: ("sensor.grid" if grid_sensor else None) if r == "grid_power" else None
    return c


def test_the_one_emptying_is_held_when_the_other_wont_stop_charging(monkeypatch):
    # #103: the Victron's 0 W ESS limit doesn't stop it (DVCC on) - a minute later the SolarEdge is held instead
    t = [1000.0]
    monkeypatch.setattr(C.time, "time", lambda: t[0])
    c = _controlled()
    f = {**_flow(3400, -4900, pv=4600, house=940), "grid": 53}
    out = c._share(_want(), f)
    assert out["battery"]["ctx"]["max_charge_w"] == 0 and out["bat2"]["intent"] == "normal"
    t[0] += 30
    assert c._share(_want(), f)["bat2"]["intent"] == "normal"  # not yet: it may just be slow to obey
    t[0] += 40
    out = c._share(_want(), f)
    assert out["bat2"]["intent"] == "hold" and out["battery"]["intent"] == "normal"
    t[0] += 300  # held: both quiet now - still held, so the circle doesn't start again
    out = c._share(_want(), {**_flow(0, 0, pv=4600, house=940), "grid": 900})
    assert out["bat2"]["intent"] == "hold" and out["battery"]["ctx"]["max_charge_w"] == 0
    t[0] += 700  # 15 minutes on: back to normal
    assert c._share(_want(), {**_flow(0, 0, pv=4600, house=940), "grid": 900})["bat2"]["intent"] == "normal"


def test_no_hold_without_a_measured_grid_or_off_normal(monkeypatch):
    t = [1000.0]
    monkeypatch.setattr(C.time, "time", lambda: t[0])
    c = _controlled()
    f = _flow(3400, -4900, pv=4600, house=940)  # no grid reading: the house might hang on the batteries alone
    for _ in range(4):
        out = c._share(_want(), f)
        t[0] += 30
    assert out["bat2"]["intent"] == "normal"
    assert c._share(_want("charge"), {**f, "grid": 50})["bat2"]["intent"] == "charge"


def test_no_hold_from_a_worked_out_grid_or_in_shadow(monkeypatch):
    t = [1000.0]
    monkeypatch.setattr(C.time, "time", lambda: t[0])
    f = {**_flow(3400, -4900, pv=4600, house=940), "grid": 53}
    for c in (_controlled(grid_sensor=False), _controlled(mode="shadow")):
        for _ in range(4):
            out = c._share(_want(), f)
            t[0] += 30
        assert out["bat2"]["intent"] == "normal"


def test_a_hold_isnt_stretched_while_it_still_leaks(monkeypatch):
    t = [1000.0]
    monkeypatch.setattr(C.time, "time", lambda: t[0])
    c = _controlled()
    f = {**_flow(3400, -4900, pv=4600, house=940), "grid": 53}
    c._share(_want(), f)
    t[0] += 70
    assert c._share(_want(), f)["bat2"]["intent"] == "hold"
    end = c._xhold[1]
    t[0] += 30
    c._share(_want(), f)  # the readings haven't caught up yet
    assert c._xhold[1] == end
