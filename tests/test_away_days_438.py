"""#438: the days the "Away" button was on are remembered - the nightly review doesn't grade the house forecast on
them, and the house forecast doesn't learn from them."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot import away
from energy_pilot.engine import Battery, without_away_days
from energy_pilot.learning import Learning

TZ = ZoneInfo("Europe/Brussels")


def test_a_day_away_is_remembered():
    now = datetime(2026, 12, 30, 9, 0, tzinfo=TZ)
    st = {}
    assert away.remember(st, {"away": [{"from": "2026-12-29T18:00", "to": "2027-01-05"}]}, now)
    assert st["away_days"] == ["2026-12-30"]
    assert not away.remember(st, {"away": [{"from": "2026-12-29T18:00", "to": "2027-01-05"}]}, now)  # once a day
    assert not away.remember(st, {"away": []}, now + timedelta(days=1))  # home: nothing added
    assert away.days(st) == {now.date()}
    # a period started ahead (a day picked) counts from its midnight
    st2 = {"away_days": ["2026-01-01"]}  # older than 120 days: dropped
    assert away.remember(st2, {"away": [{"from": "2026-12-30", "to": "2027-01-02"}]}, now)
    assert st2["away_days"] == ["2026-12-30"]


def _review(tmp_path, marked):
    day = datetime(2026, 12, 29, tzinfo=TZ)
    L = Learning(tmp_path)
    if marked:
        L.state["away_days"] = ["2026-12-29"]
    keys = [f"2026-12-29T{h:02d}" for h in range(24)]
    prices = {k: 1.0 + (h >= 17) for h, k in enumerate(keys)}
    for k in keys:
        L.expect([{"t": k + ":00:00+01:00", "house": 0.8, "sun": 0.0, "price": prices[k], "cloud": 80,
                   "house_s": 0.8, "house_m": 0.7, "house_l": 0.8, "house_cb": 0.75}])
    house = {k: 0.2 for k in keys}  # nobody home
    return L, L.review(day, house, {}, Battery(capacity_kwh=10), prices, 30)


def test_a_day_away_is_not_graded(tmp_path):
    L, rep = _review(tmp_path, True)
    assert rep["away"] is True and rep["accuracy"]["house"] is None
    for k in ("house_error", "house_err_simple", "house_err_ml", "house_err_own", "house_err_moved"):
        assert k not in rep
    assert L.margin == 0.0 and "2026-12-29" not in (L.state.get("recent") or {})
    assert rep["hours"]  # the chart still shows what happened


def test_a_normal_day_is_graded(tmp_path):
    L, rep = _review(tmp_path, False)
    assert "away" not in rep and rep["accuracy"]["house"] == 0
    assert rep["house_err_simple"] == 0.6 and "house_err_own" in rep


def _rows(day_kw):
    start = datetime(2026, 11, 1, tzinfo=TZ)
    return [(start + timedelta(days=d, hours=h), kw) for d, kw in enumerate(day_kw) for h in range(24)]


def test_a_marked_day_is_left_out_whatever_it_used():
    rows = _rows([1.0] * 20)
    marked = {datetime(2026, 11, 5).date(), datetime(2026, 11, 6).date()}
    out = without_away_days(rows, TZ, marked)
    assert len(out) == 18 * 24
    assert not any(t.date() in marked for t, _ in out)
    # fewer than 7 normal days left: all kept
    few = _rows([1.0] * 8)
    assert len(without_away_days(few, TZ, marked)) == 8 * 24
