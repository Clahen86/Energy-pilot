"""Flanders' network kWh price comes from the regulator's own workbook, like the capacity tariff - so a new year's
price is used from 1 January without an update (the year change 2026 -> 2027)."""

from datetime import date

import pytest

from energy_pilot import sources
from energy_pilot.autotariffs import AutoTariffs, flanders_kwh_from_workbook
from test_autotariffs import AREAS, _xlsx

COLS = "DEFGHIJK"


def _book(excl, incl):
    return _xlsx([{c: f"Fluvius {a}" for c, a in zip(COLS, AREAS)},
                  {"A": "Exclusief btw", "B": "Digitale meter"}, {"B": "Totaal kWh-tarief", "C": "EUR/MWh", **{c: excl for c in COLS}},
                  {"B": "Totaal kWh-tarief - exclusief nacht", "C": "EUR/MWh", **{c: 1.0 for c in COLS}},
                  {"A": "Inclusief 6% btw", "B": "Digitale meter"}, {"B": "Totaal kWh-tarief", "C": "EUR/MWh", **{c: incl for c in COLS}},
                  {"A": "Exclusief btw", "B": "Analoge meter"}, {"B": "Totaal kWh-tarief", "C": "EUR/MWh", **{c: 99.0 for c in COLS}}])


def test_kwh_read_excl_vat_digital_meter():
    out = flanders_kwh_from_workbook(_book(53.589, 56.8))
    assert out["Antwerpen"] == 5.3589 and len(out) == 8
    assert flanders_kwh_from_workbook(_xlsx([{"A": "something else"}])) == {}


def test_each_year_its_own_price(tmp_path):
    (tmp_path / "energy_pilot_autotariffs.json").write_text(
        '{"be": {"2027": {"areas": {}, "kwh": {"Antwerpen": 5.35892}, "url": "x"}}}')
    try:
        AutoTariffs(tmp_path)
        s = {"power_tariff_area": "Antwerpen"}
        assert sources.be_auto(s, date(2026, 12, 31))["net"] == pytest.approx(0.0505027)  # the built-in 2026 price
        assert sources.be_auto(s, date(2027, 1, 1))["net"] == pytest.approx(0.0535892)  # the workbook's 2027 price
        assert sources.be_auto(s, date(2027, 1, 1))["excise"] == pytest.approx(0.0392)
    finally:
        sources.BE_NET_LIVE.clear()


def test_romania_vat():
    assert sources.VAT["RO"] == 0.21
