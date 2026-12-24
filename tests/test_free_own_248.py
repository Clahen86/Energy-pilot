"""#248: Eneco gives a free half hour a week at a time chosen in its own app - typed into Energy Pilot, the plan prices
it at nothing (the battery and the car fill up then) and the savings count it as free."""

from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from energy_pilot import powerdown

TZ = ZoneInfo("Europe/Amsterdam")
NOW = datetime(2026, 12, 27, 17, 0, tzinfo=TZ)


def hours():
    return [SimpleNamespace(start=NOW + timedelta(hours=i), length=1.0, price=0.30) for i in range(4)]


def test_the_chosen_half_hour_costs_nothing():
    hs = hours()
    used = powerdown.apply_free(hs, NOW, {}, {"free_at": "2026-12-27T18:00", "free_min": 30})
    assert used and used[0]["start"] == datetime(2026, 12, 27, 18, 0, tzinfo=TZ)
    assert abs(hs[1].price - 0.15) < 1e-9 and hs[0].price == 0.30 and hs[2].price == 0.30


def test_thirty_minutes_when_no_length_is_given():
    (s,) = powerdown.own_free({"free_at": "2026-12-27T18:00"}, TZ)
    assert s["end"] - s["start"] == timedelta(minutes=30)


def test_nothing_without_a_time_or_once_it_is_over():
    assert powerdown.own_free({}, TZ) == [] and powerdown.own_free({"free_at": "x"}, TZ) == []
    hs = hours()
    assert powerdown.apply_free(hs, NOW, {}, {"free_at": "2026-12-27T15:00"}) == []
    assert all(h.price == 0.30 for h in hs)


def test_saved_as_a_setting():
    from energy_pilot import overview
    import inspect
    assert '"free_at", "free_min"' in inspect.getsource(overview)
