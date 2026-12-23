"""#322: a Fronius "Referenz für Batterieleistungsbegrenzung" (10240 W for ever) chosen as the battery's power - the
test saw no reaction and said nothing more."""

import time
from datetime import datetime, timedelta, timezone

from energy_pilot.detect import fits_role
from energy_pilot.selftest import power_still

NOW = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)


def _st(v, mins_ago):
    return {"sensor.b": {"state": str(v), "last_changed": (NOW - timedelta(minutes=mins_ago)).isoformat()}}


def test_a_battery_power_that_never_moves_is_named():
    since = (NOW - timedelta(minutes=20)).timestamp()
    assert power_still(_st(10240, 300), "sensor.b", since)
    assert not power_still(_st(-850, 2), "sensor.b", since)  # it moved during the test
    assert not power_still(_st(0, 300), "sensor.b", since)  # an idle battery reads 0 for hours


def test_a_limit_is_never_offered_as_a_power():
    a = {"unit_of_measurement": "W", "device_class": "power", "friendly_name": "WR - Hybrid Referenz für Batterieleistungsbegrenzung"}
    assert not fits_role("battery_power", "sensor.pv_anlage_wr_hybrid_referenz_fur_batterieleistungsbegrenzung", a, "fronius")
    b = {"unit_of_measurement": "W", "device_class": "power", "friendly_name": "SolarNet Leistung Batterie"}
    assert fits_role("battery_power", "sensor.solarnet_leistung_batterie", b, "fronius")


def test_setup_check_flags_a_still_battery_power():
    from types import SimpleNamespace

    from energy_pilot import setupcheck

    st = {"sensor.b": {"state": "10240", "last_changed": (NOW - timedelta(hours=5)).isoformat(),
                       "last_reported": NOW.isoformat()}}
    ov = SimpleNamespace(ha=SimpleNamespace(states=st), roles=lambda: {"battery_power": "sensor.b"}, flow=lambda: {},
                         engine=None, price_info={})
    row = next(c for c in setupcheck.run(ov, NOW) if c["key"] == "bstill")
    assert row["ok"] is False and row["goto"] == "roles"
    st["sensor.b"]["last_changed"] = (NOW - timedelta(minutes=3)).isoformat()
    assert next(c for c in setupcheck.run(ov, NOW) if c["key"] == "bstill")["ok"] is True
