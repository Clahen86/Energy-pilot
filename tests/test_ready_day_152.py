"""#152: a car to be ready on a later day waits for that day's prices; only the sun charges it meanwhile."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot.engine import ready_day

TZ = ZoneInfo("Europe/Amsterdam")


def test_ready_day_only_later_days():
    now = datetime(2026, 12, 9, 21, tzinfo=TZ)
    assert ready_day("2026-12-12", now).isoformat() == "2026-12-12"
    assert ready_day("2026-12-09", now) is None
    assert ready_day("", now) is None
    assert ready_day("junk", now) is None


def _eng(ev, known_until):
    from types import SimpleNamespace

    from energy_pilot.engine import Engine

    e = Engine.__new__(Engine)
    e.ov = SimpleNamespace(ev=lambda: ev, settings={"charger_kw": 7}, role=lambda r: None)
    e.habits = SimpleNamespace(need=lambda d: d, leave=lambda wd: None)
    e.quiet_hours = lambda part: set()
    e._evcc_ours = lambda: None
    e.power_tariff = lambda: None
    e.known_until = known_until
    return e


def _hours(now, n=27, sun_at=()):
    from energy_pilot.engine import Hour

    return [Hour(now + timedelta(hours=i), 0.10 + 0.01 * (i % 5), 0.0, 0.5, 9.0 if i in sun_at else 0.0) for i in range(n)]


def test_waits_for_the_day_and_charges_by_sun_only():
    now = datetime(2026, 12, 9, 21, tzinfo=TZ)
    hours = _hours(now, sun_at=(15,))
    ev = {"ready": "07:00", "ready_day": "2026-12-12", "cap": 20, "session_kwh": 0}
    out = _eng(ev, hours[-1].start + timedelta(hours=1))._car(hours, now, {"plug": True}, set())
    assert out["waits"] is True
    assert out["hours"] == [hours[15].start.isoformat()]


def test_charges_when_the_day_is_priced_or_nearly_empty():
    now = datetime(2026, 12, 11, 14, tzinfo=TZ)
    hours = _hours(now)
    ev = {"ready": "07:00", "ready_day": "2026-12-12", "cap": 20, "session_kwh": 0}
    out = _eng(ev, hours[-1].start + timedelta(hours=1))._car(hours, now, {"plug": True}, set())
    assert "waits" not in out and len(out["hours"]) >= 3
    now = datetime(2026, 12, 9, 21, tzinfo=TZ)
    ev = {"ready": "07:00", "ready_day": "2026-12-12", "soc": 10, "target": 80, "car_kwh": 60}
    out = _eng(ev, now + timedelta(hours=27))._car(_hours(now), now, {"plug": True}, set())
    assert "waits" not in out and out["hours"]
