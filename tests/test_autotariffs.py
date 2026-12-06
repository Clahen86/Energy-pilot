"""Tariffs that keep themselves current: Flanders' workbook, Sweden's published plans, Denmark's Energinet charges."""

import io
import zipfile
from datetime import date, datetime

from energy_pilot.autotariffs import flanders_from_workbook, plan_from_rise, sweden_from_rise


def _xlsx(rows):
    """A minimal workbook: one sheet 'ELEK Overzicht laagspanning', inline strings."""
    def cell(ref, v):
        if isinstance(v, (int, float)):
            return f'<c r="{ref}"><v>{v}</v></c>'
        return f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>'
    sheet = "".join(f'<row r="{i + 1}">' + "".join(cell(f"{c}{i + 1}", v) for c, v in r.items()) + "</row>" for i, r in enumerate(rows))
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   '<sheet name="ELEK Overzicht laagspanning" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="x"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{sheet}</sheetData></worksheet>')
    return b.getvalue()


AREAS = ["Antwerpen", "Halle-Vilvoorde", "Imewo", "Kempen", "Limburg", "Midden-Vlaanderen", "West", "Zenne-Dijle"]


def test_flanders_workbook():
    cols = "DEFGHIJK"
    rows = [{"A": "ELEKTRICITEIT"}, {c: f"Fluvius {a}" for c, a in zip(cols, AREAS)},
            {"A": "Exclusief btw", "B": "Digitale meter"}, {"B": "Capaciteitstarief - gemiddelde", "C": "EUR/kW/jaar", **{c: 50.0 for c in cols}},
            {"A": "Inclusief 6% btw", "B": "Digitale meter"}, {"B": "Capaciteitstarief - gemiddelde", "C": "EUR/kW/jaar", **{c: 53.0 + i for i, c in enumerate(cols)}}]
    out = flanders_from_workbook(_xlsx(rows))
    assert out["Antwerpen"] == 53.0 and out["Zenne-Dijle"] == 60.0 and len(out) == 8  # incl. VAT, not excl.
    assert flanders_from_workbook(_xlsx([{"A": "something else"}])) == {}  # a changed layout: nothing, not nonsense


def _rise(name, comps, product="P16"):
    return {"name": name, "product": product, "direction": "consumption", "companyName": "Test Nät AB",
            "validPeriod": {"fromIncluding": "2026-01-01", "toExcluding": "2027-01-01"}, "powerPrice": {"components": comps}}


def _comp(price, frm, to, days=("weekdays", "weekends"), start="00:00:00", end="00:00:00", n=3):
    return {"type": "peak", "price": {"priceIncVat": price}, "validPeriod": {"fromIncluding": frm, "toExcluding": to},
            "peakIdentificationSettings": {"peakIdentificationPeriod": "P1D", "peakDuration": "PT1H", "numberOfPeaksForAverageCalculation": n},
            "recurringPeriods": [{"reference": "main", "frequency": "P1D", "activePeriods": [
                {"fromIncluding": start, "toExcluding": end, "calendarPatternReferences": {"include": list(days), "exclude": []}}]}]}


def test_sweden_plans():
    today = date(2026, 12, 6)
    year = plan_from_rise(_rise("Småhus 16A", [_comp(49, "2026-01-01", "2027-01-01")]), today)
    assert year == {"price": 49.0, "off": None, "peaks": 3, "months": [], "days": "all", "from": "00:00", "to": "00:00"}
    seasons = plan_from_rise(_rise("Prislista 16A", [_comp(23, "2026-04-01", "2026-11-01", n=5), _comp(45, "2026-01-01", "2026-04-01", n=5),
                                                      _comp(45, "2026-11-01", "2027-01-01", n=5)]), today)
    assert seasons["price"] == 45 and seasons["off"] == 23 and seasons["months"] == [1, 2, 3, 11, 12] and seasons["peaks"] == 5
    winter = plan_from_rise(_rise("Säkring 16 A", [_comp(75, "2025-11-01", "2026-04-01", ("weekdays",), "07:00:00", "19:00:00"),
                                                   _comp(75, "2026-11-01", "2027-04-01", ("weekdays",), "07:00:00", "19:00:00")]), today)
    assert winter["months"] == [1, 2, 3, 11, 12] and winter["days"] == "weekdays" and winter["from"] == "07:00" and winter["off"] is None
    # two charges at once (a base and a winter one): left out, never guessed
    assert plan_from_rise(_rise("16A", [_comp(17, "2026-01-01", "2027-01-01"), _comp(40, "2026-11-01", "2027-04-01")]), today) is None
    # not households
    assert sweden_from_rise("Test Nät AB", [_rise("Högspänning 10 kV", [_comp(49, "2026-01-01", "2027-01-01")])], today) == []
    assert len(sweden_from_rise("Test Nät AB", [_rise("Småhus 16A", [_comp(49, "2026-01-01", "2027-01-01")])], today)) == 1


def test_energinet_and_own_price(tmp_path):
    from energy_pilot import sources
    from energy_pilot.gridco import GridCompany, tso_month

    g = GridCompany(tmp_path)
    g.c["tso"] = [{"gln": "5790000432752", "code": c, "note": "", "from": "2026-01-01T00:00:00", "to": None, "p": p}
                  for c, p in (("EA-001", 0.008), ("41000", 0.049), ("40000", 0.056), ("41004", 15.833333))]
    live = g.energinet(datetime(2027, 3, 1))
    assert live == {"elafgift": 0.008, "system": 0.049, "transmission": 0.056, "subscription": 15.833333}
    assert tso_month(2027, live) == round(15.833333 * 1.25, 2)
    sources.LIVE_DK.clear()
    sources.LIVE_DK.update({**live, "dso": [0.1] * 24})
    try:
        # spot 1000 kr/MWh = 1.0 + grid 0.1 + Energinet 0.105 + duty 0.008 + markup 0.012, with VAT
        assert sources.consumer_price(1000, 18, {}, "DK") == round((1.0 + 0.1 + 0.105 + 0.008 + 0.012) * 1.25, 4)
    finally:
        sources.LIVE_DK.clear()
    # nothing fetched: the built-in numbers, now with both of Energinet's tariffs (0.115)
    assert sources.consumer_price(1000, 3, {}, "DK") == round((1.0 + 0.115 + 0.115 + 0.008 + 0.012) * 1.25, 4)


def test_trip_goes_off_when_the_car_leaves():
    from energy_pilot.evsoc import trip_off

    away = {}
    assert not trip_off(away, "car", True, True, 80, 0)        # plugged in
    assert not trip_off(away, "car", True, False, 82, 100)     # unplugged at 82 % ...
    assert not trip_off(away, "car", True, True, 82, 300)      # ... back in after 3 minutes: moving it, stays on
    assert not trip_off(away, "car", True, False, 85, 400)     # left before it was full (#106)
    assert trip_off(away, "car", True, False, 85, 400 + 600)   # 10 minutes away: off
    away = {}
    assert trip_off(away, "car", True, False, 99, 0)           # left full: off at once
    assert not trip_off({}, "car", True, None, 50, 0)          # plug unknown: nothing decided


def test_sofar_sells_the_sun_in_passive_mode():
    from energy_pilot import adapters, registers

    p = adapters.PROFILES["sofar_me"]
    assert p["hold_sun"] == [(r"select\..*(?<!energy_pattern_)work_mode$", "select", "Passive")]
    lookup = registers._SOFAR_ME["controls"][r"select\..*(?<!energy_pattern_)work_mode$"]["lookup"]
    assert lookup["Passive"] == 3  # register 4608 = 3 (#85)
