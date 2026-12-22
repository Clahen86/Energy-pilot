"""#307: a power tariff counted on weekdays leaves out public holidays and holiday eves (Sweden: julafton, nyårsafton,
midsommarafton), computed offline."""
from datetime import datetime

from energy_pilot import powertariff, sources

S = {"power_tariff_hours": {"days": "weekdays", "from": "07:00", "to": "20:00", "months": [11, 12, 1, 2, 3]}}


def _c(country, *ymdh):
    old = sources.COUNTRY
    sources.COUNTRY = country
    try:
        return powertariff.counts(S, datetime(*ymdh))
    finally:
        sources.COUNTRY = old


def test_an_ordinary_weekday_counts():
    assert _c("SE", 2026, 12, 22, 12) is True


def test_swedish_holidays_and_eves_are_free():
    assert _c("SE", 2026, 12, 24, 12) is False  # julafton (a Thursday)
    assert _c("SE", 2026, 12, 25, 12) is False  # juldagen
    assert _c("SE", 2026, 12, 31, 12) is False  # nyårsafton
    assert _c("SE", 2027, 1, 6, 12) is False    # trettondedag jul


def test_midsommarafton_is_found_each_year():
    assert powertariff._eves("SE", 2026) >= {datetime(2026, 6, 19).date()}
    assert powertariff._eves("SE", 2027) >= {datetime(2027, 6, 25).date()}


def test_every_day_rules_are_unchanged():
    s = {"power_tariff_hours": {"days": "all", "from": "07:00", "to": "20:00"}}
    old = sources.COUNTRY
    sources.COUNTRY = "SE"
    try:
        assert powertariff.counts(s, datetime(2026, 12, 24, 12)) is True
    finally:
        sources.COUNTRY = old


def test_danish_christmas_eve_is_a_holiday_too():
    assert _c("DK", 2026, 12, 24, 12) is False and _c("DK", 2026, 12, 23, 12) is True
