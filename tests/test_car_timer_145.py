"""#145: a car with no charger to control, charged through its own timer (a BYD: schedule on, start and end time)."""
from datetime import datetime, timedelta, timezone

from energy_pilot import cartimer
from energy_pilot.engine import Hour, plan_car

T0 = datetime(2026, 12, 16, 18, 0, tzinfo=timezone.utc)
BYD = ["switch.byd_atto_3_schedule_enabled", "time.byd_atto_3_start_time", "time.byd_atto_3_end_time",
       "switch.byd_atto_3_climate", "time.byd_atto_3_climate_start_time"]


def _hours(prices):
    return [Hour(start=T0 + timedelta(hours=i), price=p, sell=0.05, sun=0.0, house=0.5, length=1.0) for i, p in enumerate(prices)]


def test_finds_the_timer_and_not_the_climate():
    assert cartimer.find(BYD) == {"switch": "switch.byd_atto_3_schedule_enabled", "start": "time.byd_atto_3_start_time",
                                  "end": "time.byd_atto_3_end_time"}
    assert cartimer.find(["switch.byd_atto_3_schedule_enabled", "time.byd_atto_3_start_time"]) is None
    assert cartimer.find(["switch.x_climate_schedule_enabled", "time.x_climate_start_time", "time.x_climate_end_time"]) is None


def test_one_unbroken_window_not_scattered_cheap_hours():
    # cheap 19:00, dear 20:00, cheap 21:00-23:00: scattered would take 19+21+22; one window takes 21-24
    hours = _hours([0.30, 0.10, 0.50, 0.12, 0.12, 0.12, 0.40])
    got = plan_car(hours, 21.0, 7.0, T0 + timedelta(hours=7), T0, one_run=True)
    assert got == [T0 + timedelta(hours=3), T0 + timedelta(hours=4), T0 + timedelta(hours=5)]
    assert cartimer.window(got, 1.0) == (T0 + timedelta(hours=3), T0 + timedelta(hours=6))


def test_window_across_midnight_written_as_clock_times():
    tm = cartimer.find(BYD)
    st = {"time.byd_atto_3_start_time": {"state": "01:00:00"}, "time.byd_atto_3_end_time": {"state": "05:00:00"},
          "switch.byd_atto_3_schedule_enabled": {"state": "off"}}
    a = datetime(2026, 12, 16, 23, 30, tzinfo=timezone.utc)
    calls = cartimer.calls(tm, a, a + timedelta(hours=3), st)
    assert [c["data"].get("time") for c in calls[:2]] == ["23:30:00", "02:30:00"]
    assert calls[-1] == {"domain": "switch", "service": "turn_on", "data": {"entity_id": "switch.byd_atto_3_schedule_enabled"}}
    assert not any(c["service"] == "turn_off" for c in calls)  # never off: off, the car charges at once


def test_nothing_written_when_it_is_already_set():
    tm = cartimer.find(BYD)
    a = datetime(2026, 12, 16, 1, 0, tzinfo=timezone.utc)
    st = {"time.byd_atto_3_start_time": {"state": "01:00:00"}, "time.byd_atto_3_end_time": {"state": "04:00:00"},
          "switch.byd_atto_3_schedule_enabled": {"state": "on"}}
    assert cartimer.calls(tm, a, a + timedelta(hours=3), st) == []


def test_rewrites_at_most_every_30_min_and_never_just_before_or_during():
    a = T0 + timedelta(hours=5)
    last = {"start": a.isoformat(), "end": (a + timedelta(hours=3)).isoformat(), "t": T0.timestamp()}
    b = a + timedelta(hours=1)
    assert not cartimer.due(last, b, b + timedelta(hours=3), T0 + timedelta(minutes=10))  # too soon
    assert cartimer.due(last, b, b + timedelta(hours=3), T0 + timedelta(minutes=40))
    assert not cartimer.due(last, b, b + timedelta(hours=3), a - timedelta(minutes=20))  # just before it starts
    assert not cartimer.due(last, b, b + timedelta(hours=3), a + timedelta(minutes=30))  # running


def test_the_controller_never_switches_a_timer_car():
    from energy_pilot.control import Controller

    c = Controller.__new__(Controller)
    c.car_timer = cartimer.find(BYD)
    assert c.calls("car", {"intent": "stop", "ctx": {"current": 0}}) == []
    assert c.calls("car", {"intent": "charge", "ctx": {"current": 16}}) == []


def test_timer_want_keeps_the_written_window_while_it_may_not_move():
    from energy_pilot.control import Controller

    c = Controller.__new__(Controller)
    c.car_timer = cartimer.find(BYD)
    c.engine = None
    planned = {T0 + timedelta(hours=3), T0 + timedelta(hours=4)}
    w = c._timer_want({}, planned, 60, T0, False)
    assert (w["intent"], w["ctx"]["start"], w["ctx"]["end"]) == ("timer", "21:00", "23:00")
    later = {T0 + timedelta(hours=4), T0 + timedelta(hours=5)}
    assert c._timer_want({}, later, 60, T0 + timedelta(minutes=5), False)["ctx"]["start"] == "21:00"  # 5 min later: kept
    assert c._timer_want({}, later, 60, T0 + timedelta(minutes=45), False)["ctx"]["start"] == "22:00"
    assert c._timer_want({}, set(), 60, T0, False) is None  # nothing planned: nothing written


def test_charge_now_written_once_not_moved_every_minute_255():
    from energy_pilot.control import Controller

    c = Controller.__new__(Controller)
    c.car_timer = cartimer.find(BYD)
    c.engine = None
    first = c._timer_want({"need_kwh": 14}, set(), 60, T0 + timedelta(seconds=30), True)["ctx"]
    assert first["start"] == "18:02"  # a little ahead: the car's timer starts when its time comes
    for m in (1, 2, 3, 10, 60):
        assert c._timer_want({"need_kwh": 14}, set(), 60, T0 + timedelta(minutes=m), True)["ctx"] == first
