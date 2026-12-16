"""#230: Sungrow's hold lets the sun charge (self-consumption, discharge limit at 10 W); Forced + Stop only to sell the sun."""
from types import SimpleNamespace

from energy_pilot import adapters
from energy_pilot import control as C

ENTS = ["select.ems_mode", "select.battery_forced_charge_discharge", "number.battery_forced_charge_discharge_power",
        "number.battery_max_charge_power"]


def _ctl(ents):
    c = C.Controller.__new__(C.Controller)
    c.ov = SimpleNamespace(settings={"inverter_profile": "sungrow"})
    c.platforms = {"battery": "template", "car": None}
    c.entities = {"battery": list(ents), "car": []}
    return c


def _opt(steps, pat):
    return next(v for p, _k, v in steps if p.startswith(pat))


def test_hold_is_self_consumption_without_discharge():
    steps = _ctl(ENTS + ["number.battery_max_discharge_power"]).profile_steps()
    assert _opt(steps["hold"], r"select\..*ems_mode") == "Self-consumption mode (default)"
    assert _opt(steps["hold"], r"number\..*battery_max_discharge_power") == "10"
    assert steps["hold"][0][0].startswith(r"number\..*battery_max_discharge_power")  # the limit before self-consumption
    assert _opt(steps["hold_sun"], r"select\..*ems_mode") == "Forced mode"
    assert _opt(steps["export"], r"number\..*battery_max_discharge_power") == "{max_power_w}"


def test_without_the_discharge_limit_the_old_frozen_hold():
    steps = _ctl(ENTS).profile_steps()
    assert _opt(steps["hold"], r"select\..*ems_mode") == "Forced mode"


def test_profile_still_valid():
    assert adapters.PROFILES["sungrow"]["hold_without"][0] in adapters.PROFILES["sungrow"]["optional"]
