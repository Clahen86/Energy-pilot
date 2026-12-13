"""#177: the self-test failed for Sungrow (mkaiser's Modbus package) - its battery power counts discharging as plus, and
an SH-RT at the bottom of its scaled level (0 %) sits in its low-SoC standby and takes no forced charge."""
from types import SimpleNamespace

from energy_pilot import adapters
from energy_pilot.overview import Overview

import test_selftest as T


def _ov(power_entity, key="sungrow"):
    ov = Overview.__new__(Overview)
    ov.settings, ov.engine = {}, SimpleNamespace(sign_found=lambda: None)
    ov.battery_pair = lambda: None
    ov.role = lambda name: power_entity if name == "battery_power" else None
    ov.controller = SimpleNamespace(profile_key=lambda part="battery": key)
    return ov


def test_mkaiser_battery_power_starts_with_discharging_as_plus():
    assert _ov("sensor.battery_power").battery_sign() == -1
    assert _ov("sensor.battery_discharging_power_signed").battery_sign() == -1
    assert _ov("sensor.battery_charging_power_signed").battery_sign() == 1
    assert _ov("sensor.my_own_battery_watts").battery_sign() == 1  # not one of its names: as before
    ov = _ov("sensor.battery_power")
    ov.engine = SimpleNamespace(sign_found=lambda: 1)  # the home's own learning still wins
    assert ov.battery_sign() == 1
    ov.settings = {"battery_sign": 1}  # and the owner's choice
    assert ov.battery_sign() == 1
    assert _ov("sensor.battery_power", key="growatt").battery_sign() == 1  # other profiles untouched


def test_sungrow_at_its_floor_skips_charge_instead_of_no_reaction():
    t, inv, store = T.make({"Self Use": 0, "Battery Hold": 0, "Force Charge": 0, "Force Discharge": -800}, T.OPTS, T.STEPS)
    inv.flow = lambda: {"battery": 0, "grid": 2000, "soc": 0, "has": {"battery": True}, "ev": None, "plug": False}
    t.ov.flow = inv.flow
    t.ctl.profile_key = lambda *a: "sungrow"
    assert adapters.PROFILES["sungrow"]["standby_soc"] == 1
    T.run(t)
    res = {r["step"]: (r["result"], r.get("why")) for r in store["selftest"]["results"]}
    assert res["charge"] == ("skipped", "empty")


def test_sungrow_with_charge_left_still_fails_without_reaction():
    t, inv, store = T.make({"Self Use": 0, "Battery Hold": 0, "Force Charge": 0, "Force Discharge": -800}, T.OPTS, T.STEPS)
    t.ctl.profile_key = lambda *a: "sungrow"  # level 50 %: a real fault
    T.run(t)
    res = {r["step"]: (r["result"], r.get("why")) for r in store["selftest"]["results"]}
    assert res["charge"] == ("failed", "no_reaction")
