from datetime import datetime, timedelta
import json
from zoneinfo import ZoneInfo

from energy_pilot.engine import Hour
from energy_pilot.forecastlog import KEEP_DAYS, ForecastLog

TZ = ZoneInfo("Europe/Copenhagen")


def _hours(now, n=40):
    hs = [Hour(now + timedelta(hours=i), 2.0, 0.0, 1.0, 0.1) for i in range(n)]
    rows = {h.start: {"sun": 0.2, "est": i > 30} for i, h in enumerate(hs)}
    return hs, rows


def test_waits_for_tomorrows_prices_then_keeps_one_a_day(tmp_path):
    fl = ForecastLog(tmp_path)
    now = datetime(2026, 12, 11, 10, tzinfo=TZ)
    hs, rows = _hours(now)
    assert not fl.see(now, hs, rows, now + timedelta(hours=14))  # only today's prices known, before 14:00
    later = now.replace(hour=13)
    assert fl.see(later, hs, rows, datetime(2026, 12, 13, tzinfo=TZ))
    assert not fl.see(later + timedelta(hours=1), hs, rows, datetime(2026, 12, 13, tzinfo=TZ))  # one a day
    saved = json.loads((tmp_path / "energy_pilot_forecasts.json").read_text())
    assert saved["2026-12-11"]["hours"][0]["house"] == 1.0 and saved["2026-12-11"]["hours"][31]["est"] is True


def test_without_tomorrows_prices_kept_at_14_and_30_days_only(tmp_path):
    fl = ForecastLog(tmp_path)
    start = datetime(2026, 11, 1, 14, tzinfo=TZ)
    for d in range(KEEP_DAYS + 5):
        now = start + timedelta(days=d)
        hs, rows = _hours(now, 10)
        assert fl.see(now, hs, rows, None)
    assert len(fl.days) == KEEP_DAYS and min(fl.days) == "2026-11-06"


def test_quarter_slots_are_kept_per_hour(tmp_path):
    fl = ForecastLog(tmp_path)
    now = datetime(2026, 12, 11, 13, tzinfo=TZ)
    hs = [Hour(now + timedelta(minutes=15 * i), 2.0 + i, 0.0, 0.25, 0.0, 0.25) for i in range(8)]
    assert fl.see(now, hs, {now: {"sun": 0.4}}, datetime(2026, 12, 13, tzinfo=TZ))
    h0 = fl.days["2026-12-11"]["hours"][0]
    assert len(fl.days["2026-12-11"]["hours"]) == 2 and h0["house"] == 1.0 and h0["price"] == 3.5 and h0["sun_raw"] == 0.4
