"""#345: Intelligent Octopus Go, the car only in Octopus' app (no charger in Home Assistant). Octopus gave a cheap
slot 9:00-9:30; the plan priced it as the peak, since it never saw the car charge - and the battery wasn't charged."""

from datetime import datetime, timedelta, timezone

from energy_pilot.engine import CAR_CHARGING_W, Hour, dispatch_peak, supplier_car_w

UTC = timezone.utc
T = datetime(2026, 12, 24, 9, 5, tzinfo=UTC)
SLOT = {"start": "2026-12-24T09:00:00+00:00", "end": "2026-12-24T09:30:00+00:00", "charge_in_kwh": -3.5}


def states(on: str):
    return {"binary_sensor.octopus_energy_a_1_intelligent_dispatching": {"state": on, "attributes": {"planned_dispatches": [SLOT]}}}


NO_METER = {"ev": None, "has": {"ev": False}}


def test_octopus_dispatching_tells_when_there_is_no_car_meter():
    assert supplier_car_w(states("on"), NO_METER, T) == CAR_CHARGING_W
    assert supplier_car_w(states("off"), NO_METER, T) == 0  # a dropped slot: not cheap
    assert supplier_car_w(states("on"), NO_METER, T + timedelta(minutes=30)) == 0  # after the slot
    # a car meter in Home Assistant: only it tells, as before
    assert supplier_car_w(states("on"), {"ev": 0, "has": {"ev": True}}, T) == 0
    assert supplier_car_w(states("off"), {"ev": 7000, "has": {"ev": True}}, T) == 7000


def test_the_slot_now_stays_cheap_for_the_battery():
    t0 = datetime(2026, 12, 24, 6, 0, tzinfo=UTC)
    hours = [Hour(t0 + timedelta(minutes=30 * i), 0.066 if i == 6 else 0.364, 0.0, 0.3, 0.0, 0.5) for i in range(30)]
    win = [(datetime(2026, 12, 24, 9, 0, tzinfo=UTC), datetime(2026, 12, 24, 9, 30, tzinfo=UTC), 3.5)]
    car = supplier_car_w(states("on"), NO_METER, T)
    out = dispatch_peak(hours, win, T, car, UTC, set())
    assert out[6].price == 0.066
    # ahead of the slot it still counts at the peak - Octopus often drops them
    early = dispatch_peak(hours, win, datetime(2026, 12, 24, 8, 0, tzinfo=UTC), 0.0, UTC, set())
    assert early[6].price == 0.364
