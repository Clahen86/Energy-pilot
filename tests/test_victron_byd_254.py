"""#254: a 0 % from a link coming back isn't a level; a timer window that has begun starts a little ahead; a car with
no charger power is seen by its own "charging" sensor."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from energy_pilot import batteries, cartimer
from energy_pilot.overview import Overview


def test_first_zero_is_unknown_then_real_level_taken():
    mem = {}
    assert batteries.screen_soc(mem, "b", 0.0, 10, 10, 1000) is None
    assert batteries.screen_soc(mem, "b", 50.0, 10, 10, 1060) == 50.0
    assert batteries.screen_soc(mem, "b", 49.0, 10, 10, 1120) == 49.0


def test_zero_that_holds_is_taken_and_back_from_zero_at_once():
    mem = {}
    assert batteries.screen_soc(mem, "b", 0.0, 10, 10, 0) is None
    assert batteries.screen_soc(mem, "b", 0.0, 10, 10, 700) == 0.0
    assert batteries.screen_soc(mem, "b", 50.0, 10, 10, 760) == 50.0


def test_begun_window_written_ahead_once():
    from energy_pilot.control import Controller

    c = Controller.__new__(Controller)
    c.car_timer = cartimer.find(["switch.byd_atto_3_schedule_enabled", "time.byd_atto_3_start_time", "time.byd_atto_3_end_time"])
    c.engine = None
    t0 = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)
    planned = {t0, t0 + timedelta(hours=1), t0 + timedelta(hours=2)}
    w = c._timer_want({}, planned, 60, t0 + timedelta(minutes=2, seconds=20), False)["ctx"]
    assert w["start"] == "10:04" and w["end"] == "13:00"
    assert c._timer_want({}, planned, 60, t0 + timedelta(minutes=5), False)["ctx"]["start"] == "10:04"


def test_car_charging_sensor_gives_the_car_power():
    reg = {"binary_sensor.byd_atto_3_stekker": {"entity_id": "binary_sensor.byd_atto_3_stekker", "device_id": "d"},
           "binary_sensor.byd_atto_3_opladen": {"entity_id": "binary_sensor.byd_atto_3_opladen", "device_id": "d"}}
    ov = SimpleNamespace(controller=SimpleNamespace(_ent_reg=reg), settings={"charger_kw": 11})
    st = {"binary_sensor.byd_atto_3_opladen": {"state": "on"}}
    f = Overview._ev_from_car.__get__(ov)
    assert f(st, "binary_sensor.byd_atto_3_stekker", 11500) == 11000
    assert f(st, "binary_sensor.byd_atto_3_stekker", 2000) is None  # the house doesn't use it: not charging really
    assert f({"binary_sensor.byd_atto_3_opladen": {"state": "off"}}, "binary_sensor.byd_atto_3_stekker", 11500) is None
