"""#325: a Fronius "Entladeleistung" (0 while the battery charges) chosen as the battery's power - the test said the
battery didn't charge while the grid gave 1 kW. Paired with "Ladeleistung" when it is there, named in the setup check
when it isn't, and the test says what it saw."""

from datetime import datetime, timezone
from types import SimpleNamespace

from energy_pilot.detect import one_way
from energy_pilot.selftest import _charge_unseen

NOW = datetime(2026, 12, 23, 22, tzinfo=timezone.utc)


def test_one_way_sensors_are_known():
    assert one_way("sensor.solarnet_entladeleistung", {}, "SolarNet Entladeleistung")
    assert one_way("sensor.x", {"platform": "fronius", "translation_key": "power_battery_discharge"})
    assert one_way("sensor.inv_battery_charging_power", {})
    assert not one_way("sensor.solarnet_leistung_batterie", {"platform": "fronius", "translation_key": "power_battery"}, "SolarNet Leistung Batterie")
    assert not one_way("sensor.inv_battery_charge_discharge_power", {})
    assert not one_way("sensor.battery_power", {})


def test_the_test_says_the_charge_was_not_seen():
    assert _charge_unseen({"battery": 0, "grid": 1008.6, "house": 449, "pv": 0.1, "ev": None})
    assert not _charge_unseen({"battery": 0, "grid": 450, "house": 449, "pv": 0})  # only the house
    assert not _charge_unseen({"battery": -900, "grid": 1400, "house": 449, "pv": 0})  # the battery shows it
    assert not _charge_unseen({"battery": 0, "grid": 2000, "house": 449, "pv": 0, "ev": 1500})  # the car took it


def _ov(states, roles):
    from energy_pilot.overview import Overview

    ov = SimpleNamespace(ha=SimpleNamespace(states=states), role=lambda r: roles.get(r), roles=lambda: roles)
    ov.battery_pair = lambda: Overview.battery_pair(ov)
    return ov


def test_ladeleistung_and_entladeleistung_are_paired():
    st = {"sensor.solarnet_entladeleistung": {"state": "0"}, "sensor.solarnet_ladeleistung": {"state": "1000"}}
    ov = _ov(st, {"battery_power": "sensor.solarnet_entladeleistung"})
    assert ov.battery_pair() == ("sensor.solarnet_ladeleistung", "sensor.solarnet_entladeleistung")
    assert _ov({"sensor.solarnet_entladeleistung": {"state": "0"}}, {"battery_power": "sensor.solarnet_entladeleistung"}).battery_pair() is None


def test_setup_check_names_a_one_way_battery_power():
    from energy_pilot import setupcheck

    a = lambda n: {"state": "0", "last_changed": NOW.isoformat(), "attributes": {"friendly_name": n}}
    st = {"sensor.solarnet_entladeleistung": a("SolarNet Entladeleistung"), "sensor.solarnet_leistung_batterie": a("SolarNet Leistung Batterie")}
    reg = {"sensor.solarnet_entladeleistung": {"platform": "fronius", "translation_key": "power_battery_discharge"},
           "sensor.solarnet_leistung_batterie": {"platform": "fronius", "translation_key": "power_battery"}}
    roles = {"battery_power": "sensor.solarnet_entladeleistung"}
    ov = SimpleNamespace(ha=SimpleNamespace(states=st), roles=lambda: roles, role=lambda r: roles.get(r), flow=lambda: {}, engine=None,
                         price_info={}, controller=SimpleNamespace(_ent_reg=reg))
    from energy_pilot.overview import Overview
    ov.battery_pair = lambda: Overview.battery_pair(ov)
    row = next(c for c in setupcheck.run(ov, NOW) if c["key"] == "oneway")
    assert row["ok"] is False and row["vals"]["right"] == "SolarNet Leistung Batterie"
    roles["battery_power"] = "sensor.solarnet_leistung_batterie"
    assert not any(c["key"] == "oneway" for c in setupcheck.run(ov, NOW))
