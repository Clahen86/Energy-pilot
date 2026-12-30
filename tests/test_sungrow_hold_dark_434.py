"""#434: Sungrow's hold is self-consumption with a 10 W discharge limit, so the sun can charge - at night there's no sun
to take in, and the level still slid: then the stiff hold (Forced + Stop), back to the soft one when the sun is up."""
from types import SimpleNamespace

from energy_pilot import adapters
from energy_pilot import control as C

ENTS = ["select.ems_mode", "select.battery_forced_charge_discharge", "number.battery_forced_charge_discharge_power",
        "number.battery_max_charge_power", "number.battery_max_discharge_power"]


def _ctl(pv):
    c = C.Controller.__new__(C.Controller)
    flow = {"pv": pv}
    c.ov = SimpleNamespace(settings={"inverter_profile": "sungrow"}, flow=lambda: flow)
    c.platforms = {"battery": "template", "car": None}
    c.entities = {"battery": list(ENTS), "car": []}
    return c, flow


def test_dark_after_ten_minutes_light_again_over_100_w():
    c, flow = _ctl(5)
    assert not c._dark(now=1000)
    assert not c._dark(now=1000 + C.DARK_S - 1)
    assert c._dark(now=1000 + C.DARK_S)
    flow["pv"] = 60  # between: stays dark (no flipping at dawn)
    assert c._dark(now=2000)
    flow["pv"] = 150
    assert not c._dark(now=2100)
    flow["pv"] = 60
    assert not c._dark(now=2200)


def test_no_solar_measured_keeps_the_soft_hold():
    c, _ = _ctl(None)
    assert not c._dark(now=0) and not c._dark(now=10_000)


def test_only_sungrow_has_it_and_its_dark_hold_is_forced_stop():
    assert adapters.PROFILES["sungrow"]["hold_dark"] is True
    hs = dict((p, v) for p, _k, v in adapters.PROFILES["sungrow"]["hold_sun"])
    assert hs[r"select\..*ems_mode.*$"] == "Forced mode"
    assert sum(1 for p in adapters.PROFILES.values() if p.get("hold_dark")) == 1


def test_sun_under_the_house_is_no_sun_to_spare():
    """#434: 300 W of sun under a 900 W house charges nothing - Forced + Stop, until the sun is over the house."""
    c, flow = _ctl(300)
    flow["house"] = 900
    assert not c._dark(now=0) and c._dark(now=700)
    flow["pv"], flow["house"] = 1100, 900  # 200 W to spare: the sun can charge again
    assert not c._dark(now=800)
