"""#306: surcharge and transport typed as on the bill, VAT included - the VAT is taken out, then added once."""
from energy_pilot.sources import consumer_price


def test_typed_with_vat_is_not_taxed_twice():
    s = {"vat": 0.06, "markup": 0.0106, "transfer": {"day": 0.0530, "night": 0.0530}, "price_fields_vat": True}
    s0 = {"vat": 0.06, "markup": 0.01, "transfer": {"day": 0.05, "night": 0.05}}
    assert abs(consumer_price(100.0, 12, s, "BE") - consumer_price(100.0, 12, s0, "BE")) < 1e-3


def test_off_by_default():
    s = {"vat": 0.06, "markup": 0.01, "transfer": {"day": 0.05, "night": 0.05}}
    assert consumer_price(100.0, 12, s, "BE") == round((0.1 + 0.06) * 1.06, 4)


def test_flanders_fills_in_grid_and_excise():
    from datetime import date

    from energy_pilot.sources import be_auto

    a = be_auto({"power_tariff_area": "Limburg"}, date(2026, 12, 22))
    assert round(a["net"] * 1.06 * 100, 5) == 5.75257  # the tester's own contract (Limburg, incl. VAT)
    assert round(a["excise"] * 1.06 * 100, 5) == 4.4732
    assert be_auto({"power_tariff_area": "Limburg", "markup": 0.07}) is None  # typed by hand: kept
    assert be_auto({"power_tariff_area": "Limburg", "markup": 0.07, "be_auto": True}) is not None
    assert be_auto({}) is None  # no area known


def test_flemish_price_includes_them_once():
    s = {"vat": 0.06, "power_tariff_area": "Limburg"}
    p = consumer_price(100.0, 12, s, "BE")
    assert p > consumer_price(100.0, 12, {"vat": 0.06}, "BE")
