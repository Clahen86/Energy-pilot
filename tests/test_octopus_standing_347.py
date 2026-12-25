"""#347 follow-up: Octopus' standing charge read from its integration - no typing it in, and a new one counts by itself."""

from energy_pilot.web import octopus_standing


def test_import_meter_only():
    st = {"sensor.octopus_energy_electricity_22l1_200_export_current_standing_charge": {"state": "0.0", "attributes": {"is_export": True}},
          "sensor.octopus_energy_gas_g1_m1_current_standing_charge": {"state": "0.31", "attributes": {}},
          "sensor.octopus_energy_electricity_22l1_100_current_standing_charge": {"state": "0.5122", "attributes": {"is_export": False}}}
    assert octopus_standing(st) == 0.5122
    assert octopus_standing({}) is None


def test_on_the_bill_when_none_is_typed_in():
    from datetime import datetime
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo

    from energy_pilot.web import _bill

    states = {"sensor.octopus_energy_electricity_22l1_100_current_standing_charge": {"state": "0.5", "attributes": {}}}
    ov = SimpleNamespace(settings={}, role=lambda r: None, ha=SimpleNamespace(states=states))
    led = {"month_from": "2026-12-01", "month_cost": 50.0, "month_kwh": 100.0}
    b = _bill(ov, led, datetime(2026, 12, 11, tzinfo=ZoneInfo("Europe/London")), "GB")
    assert {"kind": "supplier", "name": "Octopus", "kr": 15.5} in b["subs"] and "supplier" not in b["missing"]
    ov.settings = {"bill_fixed_day": 0.6}  # typed in: the owner's own figure wins
    b = _bill(ov, led, datetime(2026, 12, 11, tzinfo=ZoneInfo("Europe/London")), "GB")
    assert not any(x["kind"] == "supplier" for x in b["subs"])
