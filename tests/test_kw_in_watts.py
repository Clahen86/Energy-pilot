"""#144: a SmartEVSE power sensor says "kW" but sends watts - 9633 "kW" counted 25068 kWh in a day."""
from datetime import datetime, timezone

from energy_pilot import overview
from energy_pilot.ghost import Ghosts


def test_a_kw_sensor_with_a_huge_value_is_watts_and_remembered():
    st = {"entity_id": "sensor.smartevse_power", "state": "9633", "attributes": {"unit_of_measurement": "kW"}}
    assert overview._watts(st) == 9633
    assert "sensor.smartevse_power" in overview.W_AS_KW
    assert overview._watts({**st, "state": "7.4"}) == 7.4  # seen in watts before: still watts
    assert overview._watts({"entity_id": "sensor.other", "state": "3.2", "attributes": {"unit_of_measurement": "kW"}}) == 3200


def test_the_car_count_skips_an_impossible_power():
    g, now = Ghosts.__new__(Ghosts), datetime(2026, 12, 9, 7, tzinfo=timezone.utc)
    g.s = {}
    g.see("car", now, True, 0, 0.2, 30)
    g.see("car", now, True, 9_633_000, 0.2, 30)
    assert not (g.part("car").get("today") or {}).get("kwh")
    g.see("car", now, True, 9633, 0.2, 3600)
    assert round(g.part("car")["today"]["kwh"], 2) == 9.63


def test_no_plug_sensor_the_power_tells():
    """#147: a Clever charger with only a meter - its charges are learned, pauses of smart charging included."""
    from datetime import timedelta

    g, t0 = Ghosts.__new__(Ghosts), datetime(2026, 12, 9, 22, tzinfo=timezone.utc)
    g.s = {}
    assert not g.plug_from_power("car", t0, 0)
    assert g.plug_from_power("car", t0, 3700)
    assert g.plug_from_power("car", t0 + timedelta(hours=2), 0)  # a pause: still in
    assert not g.plug_from_power("car", t0 + timedelta(hours=4), 0)  # done
