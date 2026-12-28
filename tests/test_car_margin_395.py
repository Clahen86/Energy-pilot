"""#395: planned to the minute before 08:00, the car started a little late and was short. A ready time gets about an
hour more planned - the cheapest one; a car with nothing left to charge gets none."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from energy_pilot.engine import Engine, Hour

TZ = ZoneInfo("Europe/Amsterdam")
NOW = datetime(2026, 12, 28, 20, 0, tzinfo=TZ)


def _eng(ev):
    e = Engine.__new__(Engine)
    e.ov = SimpleNamespace(ev=lambda: ev, settings={"charger_kw": 11}, role=lambda r: None)
    e.habits = SimpleNamespace(need=lambda d: d, leave=lambda wd: None)
    e.quiet_hours = lambda part: set()
    e._evcc_ours = lambda: None
    e.power_tariff = lambda: None
    return e


def _night():
    return [Hour(NOW + timedelta(hours=i), 0.10 + 0.01 * i, 0.0, 0.4, 0.0) for i in range(14)]


def test_ready_time_gets_a_spare_hour():
    out = _eng({"cap": 44, "session_kwh": 0, "ready": "08:00"})._car(_night(), NOW, {"plug": True}, set())
    assert len(out["hours"]) == 5, "44 kWh at 11 kW is 4 hours - one more planned"
    assert out["need"] == 44, "the need shown is the car's own"


def test_no_margin_without_ready_time_or_need():
    assert len(_eng({"cap": 44, "session_kwh": 0})._car(_night(), NOW, {"plug": True}, set())["hours"]) == 4
    assert _eng({"cap": 44, "session_kwh": 44, "ready": "08:00"})._car(_night(), NOW, {"plug": True}, set())["hours"] == []
