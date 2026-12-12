"""#186: a leaving time Energy Pilot only learned never makes the car charge in peak hours - one the user sets does."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from energy_pilot.engine import Engine, Hour

TZ = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 12, 12, 12, 30, tzinfo=TZ)  # a Saturday, plugged in at midday


def _eng(ev, leave):
    e = Engine.__new__(Engine)
    e.ov = SimpleNamespace(ev=lambda: ev, settings={"charger_kw": 7}, role=lambda r: None)
    e.habits = SimpleNamespace(need=lambda d: d, leave=lambda wd: leave if wd == 5 else None)
    e.quiet_hours = lambda part: set()
    e._evcc_ours = lambda: None
    e.power_tariff = lambda: None
    return e


def _tempo():
    # Peak 06-22 (0.192), off-peak 22-06 (0.154) - French Tempo
    start = NOW.replace(minute=0)
    return [Hour(start + timedelta(hours=i), 0.154 if (start + timedelta(hours=i)).hour in (22, 23, 0, 1, 2, 3, 4, 5) else 0.192,
                 0.0, 0.4, 0.0) for i in range(30)]


def _peak(out, hours):
    price = {h.start.isoformat(): h.price for h in hours}
    return [t for t in out["hours"] if price[t] > 0.16]


def test_learned_time_does_not_force_peak_hours():
    hours = _tempo()
    out = _eng({"cap": 30, "session_kwh": 0}, (16, 20))._car(hours, NOW, {"plug": True}, set())
    assert out["hours"] and not _peak(out, hours)
    assert "short_kwh" not in out


def test_user_time_still_charges_before_it():
    hours = _tempo()
    out = _eng({"cap": 30, "session_kwh": 0, "ready": "16:20"}, None)._car(hours, NOW, {"plug": True}, set())
    assert _peak(out, hours)


def test_learned_time_kept_when_cheap_hours_lie_before_it():
    # Leaves Sunday 07:00 (learned): the night's off-peak hours are before it - used as before
    hours = _tempo()
    e = _eng({"cap": 20, "session_kwh": 0}, None)
    e.habits = SimpleNamespace(need=lambda d: d, leave=lambda wd: (7, 0) if wd == 6 else None)
    out = e._car(hours, NOW, {"plug": True}, set())
    assert out["hours"] and not _peak(out, hours)
    assert out["until"].hour == 7
