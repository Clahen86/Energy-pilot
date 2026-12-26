"""#360: after a peak the battery gave 450 W for minutes while the house was back under the month's peak (3.4 kW) -
from the reserve kept for peaks. In the minutes after, it holds again as soon as nothing goes over."""
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from energy_pilot.control import Controller


def _ctl(limit_kw=3.4):
    c = Controller.__new__(Controller)
    c.engine = SimpleNamespace(power_tariff=lambda: {"limit_kw": limit_kw}, tz=ZoneInfo("Europe/Brussels"))
    c.ov = SimpleNamespace(settings={"power_tariff_price": 4.0})
    return c


def test_under_the_peak_after_it_nothing_to_cover():
    c = _ctl()
    assert c._peak_guard({"grid": 4900, "battery": 0}, now=1000) is True
    f = {"grid": 2423, "battery": -454}  # the house at 2.9 kW, the battery giving: under the 3.2 kW it steps in at
    assert c._peak_guard(f, now=1060) is True  # (still in the minutes after the peak)
    assert c._peak_need_w(f) < 0  # … but nothing over it: intents() keeps the plan's hold


def test_over_the_peak_still_covered():
    c = _ctl()
    f = {"grid": 2900, "battery": -900}  # the house at 3.8 kW
    assert c._peak_need_w(f) > 0 and c._peak_cap(f) == 1000
