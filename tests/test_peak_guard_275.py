"""#275: a sauna took the house to 6 kW while the battery held - the capacity tariff's peak went from 2.5 to 3.6 kW.
Near the month's peak the battery runs as normal at once and covers the house, for a few minutes after."""
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from energy_pilot.control import Controller


def _ctl(limit_kw=2.5):
    c = Controller.__new__(Controller)
    c.engine = SimpleNamespace(power_tariff=lambda: {"limit_kw": limit_kw}, tz=ZoneInfo("Europe/Brussels"))
    c.ov = SimpleNamespace(settings={"power_tariff_price": 4.0})
    return c


def test_peak_lets_the_battery_cover_the_house():
    c = _ctl()
    assert c._peak_guard({"grid": 1200}, now=1000) is False
    assert c._peak_guard({"grid": 4000}, now=1000) is True
    assert c._peak_guard({"grid": 800}, now=1100) is True  # still covering, a few minutes after
    assert c._peak_guard({"grid": 800}, now=1000 + c.PEAK_HOLD_S + 1) is False


def test_no_tariff_no_guard():
    c = _ctl()
    c.engine.power_tariff = lambda: None
    assert c._peak_guard({"grid": 6000}, now=1) is False


def test_the_reserve_is_kept_for_peaks():
    from energy_pilot.engine import peak_reserve

    c = _ctl()
    c.ov.settings["peak_reserve"] = 25
    assert peak_reserve(c.ov.settings) == 25
    assert c._below_peak_reserve({"soc": 20}) is True
    assert c._below_peak_reserve({"soc": 40}) is False
    c.ov.settings["peak_reserve"] = None
    assert c._below_peak_reserve({"soc": 20}) is False


def test_only_what_goes_over_the_peak():
    """#279: the battery covered the whole house - it only needs to keep the grid under the month's peak."""
    c = _ctl(limit_kw=3.4)
    assert c._peak_cap({"grid": 6000, "battery": 0}) == 3000  # 6.0 - 3.2 kW = 2.8 -> 3.0 kW (500 W steps)
    assert c._peak_cap({"grid": 3200, "battery": -2800}) == 3000  # already giving: the same cap, no new write
    assert c._peak_cap({"grid": 500, "battery": 0}) == 500  # the peak gone: the least
