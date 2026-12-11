"""GitHub #172: Belgian dynamic deals - ((EPEX x factor) + taxes) x VAT, for buying and selling."""
from types import SimpleNamespace

from energy_pilot import sources
from energy_pilot.engine import Engine


def test_buy_factor():
    s = {"vat": 0.06, "markup": 0.133471, "price_mult": 1.12}
    assert abs(sources.consumer_price(210.0, 12, s, "BE") - 0.39079) < 0.0001  # the issue's own example
    assert sources.consumer_price(210.0, 12, {"vat": 0.06}, "BE") == round(0.21 * 1.06, 4)
    assert sources._factor("x") == 1.0 and sources._factor(0) == 1.0


def test_sell_factor_and_vat():
    eng = Engine.__new__(Engine)
    eng.ov = SimpleNamespace(settings={"sell_mult": 0.8, "sell_extra": -0.05, "sell_vat": 6})
    eng.market_spot = lambda: {"t": 0.21}
    eng.ha = None
    assert abs(eng.market_sell()["t"] - 0.12508) < 0.0001  # ((0.21 x 0.8) - 0.05) x 1.06
