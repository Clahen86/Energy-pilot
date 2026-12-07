"""A car measured only through its maker's cloud (#107): the meters tell when it charges."""
from energy_pilot.selftest import _expect_car


def test_start_seen_on_the_meters_when_the_car_says_zero():
    base = {"kw": 5.5, "used0": 1600, "cloud": True}
    assert _expect_car("start", {"ev": 0, "grid": 7700, "pv": 0, "grid_measured": True}, base) is True
    assert base["est"] is True
    assert _expect_car("stop", {"ev": 0, "grid": 7600, "pv": 0, "grid_measured": True}, base) is False  # still drawing: not stopped
    assert _expect_car("stop", {"ev": 0, "grid": 1700, "pv": 0, "grid_measured": True}, base) is True


def test_no_jump_is_still_no_reaction():
    base = {"kw": 5.5, "used0": 1600, "cloud": True}
    assert _expect_car("start", {"ev": 0, "grid": 2500, "pv": 0, "grid_measured": True}, base) is False
    assert not base.get("est")


def test_real_car_power_works_as_before():
    base = {"kw": 7.4, "used0": 500}
    assert _expect_car("start", {"ev": 7000, "grid": 7500}, base) is True
    assert not base.get("est")
    assert _expect_car("stop", {"ev": 0, "grid": 500}, base) is True


def test_a_wall_charger_isnt_judged_by_the_meters():
    base = {"kw": 5.5, "used0": 1600}  # not a cloud car
    assert _expect_car("start", {"ev": 0, "grid": 7700, "grid_measured": True}, base) is False


def test_stop_by_the_meters_though_the_cloud_still_says_charging():
    base = {"kw": 5.5, "used0": 1600, "cloud": True, "est": True}
    assert _expect_car("stop", {"ev": 5500, "grid": 1700, "grid_measured": True}, base) is True  # the cloud lags (#107)
    assert _expect_car("stop", {"ev": 0, "grid": 6900, "grid_measured": True}, base) is False  # still drawing


def test_stop_by_the_meters_when_the_cloud_saw_the_start_in_time():
    """#107 again: the cloud reported 5.5 kW at the start (no meter guess), and still did after the stop."""
    base = {"kw": 5.5, "used0": 1600, "cloud": True}
    assert _expect_car("start", {"ev": 5500, "grid": 7100, "pv": 0, "grid_measured": True}, base) is True
    assert not base.get("est")
    assert _expect_car("stop", {"ev": 5500, "grid": 1700, "pv": 0, "grid_measured": True}, base) is True


class _Eng:
    def charger_kw(self):
        return 5.5


REG = {"sensor.enni_charging_power": {"entity_id": "sensor.enni_charging_power", "platform": "myskoda", "device_id": "d1"},
       "sensor.enni_charging_state": {"entity_id": "sensor.enni_charging_state", "platform": "myskoda", "device_id": "d1",
                                      "translation_key": "charging_state"}}


def _ov(platform="myskoda"):
    from types import SimpleNamespace

    from energy_pilot.overview import Overview

    ov = Overview.__new__(Overview)
    reg = {k: {**v, "platform": platform} for k, v in REG.items()}
    ov.engine, ov.settings, ov.controller = _Eng(), {}, SimpleNamespace(_ent_reg=reg)
    ov.roles = lambda: {"ev_power": "sensor.enni_charging_power"}
    return ov


def test_guess_needs_the_car_to_say_charging():
    st = {"sensor.enni_charging_state": {"state": "charging"}}
    assert _ov()._ev_guess(st, "sensor.enni_charging_power", 7100) == 5500
    assert _ov()._ev_guess(st, "sensor.enni_charging_power", 1600) is None  # the house doesn't use that much
    st = {"sensor.enni_charging_state": {"state": "readyForCharging"}}
    assert _ov()._ev_guess(st, "sensor.enni_charging_power", 7100) is None


def test_no_guess_for_a_wall_charger():
    st = {"sensor.enni_charging_state": {"state": "charging"}}
    assert _ov("easee")._ev_guess(st, "sensor.enni_charging_power", 7100) is None


def test_own_guess_alone_doesnt_pass_the_start():
    base = {"kw": 5.5, "used0": 6000, "cloud": True}  # an oven was already on
    assert _expect_car("start", {"ev": 5500, "ev_est": True, "grid": 7000, "grid_measured": True}, base) is False


def test_a_cloud_reading_above_what_the_house_uses_is_stale():
    """#107: the cloud said 5 kW while the meters showed 1.6 kW in all - the car had stopped."""
    assert _ov()._cloud_ev_stale(5000, 1575) is True
    assert _ov()._cloud_ev_stale(5000, 6700) is False  # really charging
    assert _ov()._cloud_ev_stale(0, 1575) is False
    assert _ov("easee")._cloud_ev_stale(5000, 1575) is False  # a wall charger measures itself
