"""Solinteg through SolaX Modbus (#92), and sun nobody foresaw let into a battery whose hold keeps it out."""

from types import SimpleNamespace

from energy_pilot import adapters
from energy_pilot import control as ctl_mod
from energy_pilot.control import Controller

ENTS = ["select.solinteg_inverter_working_mode", "number.solinteg_inverter_ems_battctrl_charge_discharge_power_target",
        "number.solinteg_inverter_import_limit", "number.solinteg_inverter_battery_soc_min_on_grid"]


def test_solinteg_is_found_and_runs_battctrl_in_kw():
    assert adapters.guess_profile(ENTS, {"solax_modbus"}, None) == "solinteg_solax"
    assert adapters.guess_profile(ENTS, {"solax_modbus"}, "MHT-20K-40") == "solinteg_solax"
    p = adapters.PROFILES["solinteg_solax"]
    calls = adapters.resolve(p["charge"], ENTS, {"power_kw": 3.2})
    # the mode first (switching it resets the power), then the power; minus = charging
    assert calls[0]["data"]["option"] == "EMS BattCtrl" and calls[1]["data"]["value"] == -3.2
    assert adapters.resolve(p["export"], ENTS, {"power_kw": 2.0})[1]["data"]["value"] == 2.0
    assert adapters.resolve(p["hold"], ENTS, {})[1]["data"]["value"] == 0
    assert adapters.resolve(p["normal"], ENTS, {})[0]["data"]["option"] == "EMS General"
    assert not adapters.missing(adapters.check({i: p[i] for i in ("normal", "hold", "charge")}, ENTS))


def test_sun_nobody_foresaw_goes_into_the_battery_while_holding(monkeypatch):
    c = Controller.__new__(Controller)
    t = [1000.0]
    monkeypatch.setattr(ctl_mod.time, "time", lambda: t[0])
    bat = SimpleNamespace(max_soc=100)
    out = {"grid": -1200, "battery": 0, "soc": 60}
    assert not c._sun_into_hold(out, bat)
    t[0] += 4 * 60
    assert not c._sun_into_hold(out, bat)  # not yet five minutes
    t[0] += 61
    assert c._sun_into_hold(out, bat)  # normal now: the sun fills it
    t[0] += 60
    assert c._sun_into_hold({"grid": 0, "battery": 1100, "soc": 61}, bat)  # charging from the sun: stays
    t[0] += 60
    assert c._sun_into_hold({"grid": 0, "battery": -800, "soc": 61}, bat)  # giving: not at once …
    t[0] += 61
    assert not c._sun_into_hold({"grid": 0, "battery": -800, "soc": 61}, bat)  # … but after a minute: holding again
    t[0] += 10 * 60
    assert not c._sun_into_hold({"grid": -1200, "battery": 0, "soc": 99}, bat)  # nearly full: nothing to let in
    assert not c._sun_into_hold({"grid": -1200, "battery": 900, "soc": 60}, bat)  # its hold takes the sun anyway


def test_only_where_the_profile_asks_for_it():
    c = Controller.__new__(Controller)
    c.ov = SimpleNamespace(settings={"inverter_profile": "solax_modbus"})
    c.testing, c.mode, c.blocked, c.bat_parts = set(), (lambda p: "control"), (lambda p: False), (lambda: [])
    c.profile_key = lambda p: "solax_modbus"  # its hold rewrites a floor in EEPROM: never toggled
    assert not c._sun_in_ok()
    c.profile_key = lambda p: "solinteg_solax"
    assert c._sun_in_ok()
    c.mode = lambda p: "shadow"
    assert not c._sun_in_ok()
