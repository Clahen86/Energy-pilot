"""#248: Eneco's free half hour can be moved each week - "Repeat every week" keeps the same weekday and time every
week from the one typed in, until it is changed."""

from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from energy_pilot import powerdown

TZ = ZoneInfo("Europe/Amsterdam")
W = {"free_at": "2026-12-20T18:00", "free_min": 30, "free_weekly": True}  # a Sunday


def test_once_without_repeat():
    (s,) = powerdown.own_free({"free_at": "2026-12-20T18:00"}, TZ, datetime(2026, 12, 27, 17, 0, tzinfo=TZ))
    assert s["start"] == datetime(2026, 12, 20, 18, 0, tzinfo=TZ)


def test_the_next_week_and_the_one_after():
    now = datetime(2026, 12, 27, 17, 0, tzinfo=TZ)
    got = powerdown.own_free(W, TZ, now)
    assert [g["start"] for g in got] == [datetime(2026, 12, 27, 18, 0, tzinfo=TZ), datetime(2027, 1, 3, 18, 0, tzinfo=TZ)]
    assert all(g["end"] - g["start"] == timedelta(minutes=30) for g in got)


def test_the_one_running_now_is_kept():
    now = datetime(2026, 12, 27, 18, 10, tzinfo=TZ)
    assert powerdown.own_free(W, TZ, now)[0]["start"] == datetime(2026, 12, 27, 18, 0, tzinfo=TZ)
    later = datetime(2026, 12, 27, 18, 30, tzinfo=TZ)  # just over: next week's
    assert powerdown.own_free(W, TZ, later)[0]["start"] == datetime(2027, 1, 3, 18, 0, tzinfo=TZ)


def test_not_before_the_first_one():
    now = datetime(2026, 12, 15, 12, 0, tzinfo=TZ)
    assert powerdown.own_free(W, TZ, now)[0]["start"] == datetime(2026, 12, 20, 18, 0, tzinfo=TZ)


def test_same_clock_time_through_summer_time():
    s = {**W, "free_at": "2027-03-21T18:00"}
    now = datetime(2027, 3, 27, 12, 0, tzinfo=TZ)  # summer time starts on 28 March
    assert powerdown.own_free(s, TZ, now)[0]["start"].hour == 18


def test_the_plan_prices_this_weeks_free():
    now = datetime(2026, 12, 27, 17, 0, tzinfo=TZ)
    hs = [SimpleNamespace(start=now + timedelta(hours=i), length=1.0, price=0.30) for i in range(4)]
    used = powerdown.apply_free(hs, now, {}, W)
    assert used and abs(hs[1].price - 0.15) < 1e-9 and hs[0].price == 0.30


def test_saved_and_shown():
    import inspect
    from pathlib import Path

    from energy_pilot import overview

    assert '"free_weekly"' in inspect.getsource(overview)
    page = (Path(overview.__file__).parent / "frontend" / "index.html").read_text(encoding="utf-8")
    assert 'tog("free_weekly")' in page and "Elke week herhalen" in page
