"""#241: a car that charges slower than planned is warned about early, not 10 minutes before it leaves."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from energy_pilot.alerts import Alerts

NOW = datetime(2026, 12, 18, 1, 0, tzinfo=timezone.utc)


def _car(h):
    return {"ready": (NOW + timedelta(hours=7)).isoformat(), "slot_min": 60, "need_kwh": 30.0,
            "hours": [(NOW + timedelta(hours=i)).isoformat() for i in range(h)]}


def _eng(kw=7.4):
    return SimpleNamespace(ov=SimpleNamespace(settings={"charger_kw": kw}), car_size=None)


def test_slow_car_is_short():
    # 4 planned hours at 7.4 kW would give ~30 kWh; at 4 kW it gives 16 - 14 short
    assert Alerts._slow_short(_eng(), _car(4), {"ev": 4000}, NOW) == 14.0


def test_as_planned_or_not_charging_says_nothing():
    assert Alerts._slow_short(_eng(), _car(4), {"ev": 7300}, NOW) is None
    assert Alerts._slow_short(_eng(), _car(4), {"ev": 0}, NOW) is None
