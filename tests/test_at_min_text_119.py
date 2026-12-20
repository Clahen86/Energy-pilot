"""#119: a battery at its minimum isn't "saving the power for later"."""
from types import SimpleNamespace

from energy_pilot.overview import DECISIONS, Overview


def _ov(soc):
    ov = Overview.__new__(Overview)
    ov.engine = SimpleNamespace(result={"battery": {"now": "hold", "target": 15, "saving": 0, "steps": [{}]}},
                                settings=lambda: SimpleNamespace(min_soc=15.0))
    ov.controller = None
    ov.flow = lambda: {"soc": soc}
    ov.sell_sun = lambda: False
    return ov


def test_at_minimum_says_so():
    assert _ov(13.8).engine_decision("en")["key"] == "AT_MIN"
    assert _ov(50).engine_decision("en")["key"] == "FREE_HOLD"
    assert all("AT_MIN" in v for v in DECISIONS.values())
