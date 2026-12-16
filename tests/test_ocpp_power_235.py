"""OCPP has several power sensors: only the one the car takes counts as the car's power (#235)."""

from energy_pilot.detect import CHARGER_NOT_POWER


def test_ocpp_export_offered_reactive_are_not_the_cars_power():
    for e in ("sensor.charger_power_active_export", "sensor.charger_power_offered", "sensor.charger_power_reactive_import"):
        assert CHARGER_NOT_POWER.search(e), e
    assert not CHARGER_NOT_POWER.search("sensor.charger_power_active_import")
    assert not CHARGER_NOT_POWER.search("sensor.easee_power")
