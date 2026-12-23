"""#323: a Fronius owner swapped three sensors (the house's load as the battery, the meter's power factor as the grid).
A power factor is never offered as a power, Fronius' own keys find the parts, and the setup check names a swap."""

from datetime import datetime, timezone
from types import SimpleNamespace

from energy_pilot.detect import BY_KEY, fits_role


def test_a_power_factor_is_no_power():
    a = {"friendly_name": "Smart Meter TS 65A-3 Leistungsfaktor"}
    assert not fits_role("grid_power", "sensor.smart_meter_ts_65a_3_leistungsfaktor", a, "fronius")
    assert not fits_role("grid_power", "sensor.x", {"device_class": "power_factor"}, None)
    assert fits_role("grid_power", "sensor.smart_meter_ts_65a_3_wirkleistung", {"unit_of_measurement": "kW", "friendly_name": "Wirkleistung"}, "fronius")


def test_fronius_keys_name_the_parts():
    assert BY_KEY["fronius|power_battery"] == "battery_power" and BY_KEY["fronius|power_load_consumed"] == "house_power"


def test_setup_check_names_a_swap():
    from energy_pilot import setupcheck

    now = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)
    st = {"sensor.load": {"state": "300", "last_changed": now.isoformat(), "attributes": {"friendly_name": "SolarNet Leistung Verbrauch"}}}
    reg = {"sensor.load": {"platform": "fronius", "translation_key": "power_load_consumed"}}
    ov = SimpleNamespace(ha=SimpleNamespace(states=st), roles=lambda: {"battery_power": "sensor.load"}, flow=lambda: {}, engine=None,
                         price_info={}, controller=SimpleNamespace(_ent_reg=reg))
    row = next(c for c in setupcheck.run(ov, now) if c["key"] == "swap")
    assert row["ok"] is False and "Verbrauch" in row["vals"]["list"]
    ov.roles = lambda: {"house_power": "sensor.load"}
    assert next(c for c in setupcheck.run(ov, now) if c["key"] == "swap")["ok"] is True
