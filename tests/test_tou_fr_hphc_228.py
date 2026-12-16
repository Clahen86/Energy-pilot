"""#228: a French HP/HC contract - the off-peak price at night, the peak price by day."""
from datetime import datetime

from energy_pilot.sources import TOU_PRESETS, tou_price


def test_hphc_preset_prices():
    p = TOU_PRESETS["fr_hphc"]
    assert tou_price(p, datetime(2026, 12, 15, 23, 0)) == 0.2068
    assert tou_price(p, datetime(2026, 12, 16, 5, 59)) == 0.2068
    assert tou_price(p, datetime(2026, 12, 16, 12, 0)) == 0.27
