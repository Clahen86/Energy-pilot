"""The picture to share: what was paid this month, and what was learned - each only once it is known."""

from types import SimpleNamespace

from energy_pilot.ledger import Ledger
from energy_pilot.web import _share_facts

from test_ledger import T, run


def test_month_cost_and_first_day(tmp_path):
    led = Ledger(tmp_path)
    # the battery covers 2 kW of house at 3.00 for an hour: paid 0, without it 6.00
    run(led, [{"battery": -2000, "pv": 0, "house": 2000, "soc": 50}] * 60, 3.0)
    s = led.summary(T)
    assert s["month_from"] == "2026-11-07"
    assert round(s["month_cost"] + s["month"], 2) == round(s["month_cost"] + sum(s["month_days"]["bat"]), 2)


class _Eng:
    def __init__(self, state, pv=True, rt=None):
        self.learning = SimpleNamespace(state=state)
        self.ov = SimpleNamespace(role=lambda r: "sensor.pv" if pv and r == "pv_power" else None)
        self.cycles = SimpleNamespace(round_trip=lambda: rt)


def test_facts_only_when_known():
    young = _Eng({"reports": [{}] * 3, "solar_bias": {"clear": 0.73}, "house_hist": {}, "habits": {"need": [19.0]}})
    f = _share_facts(young)
    assert f.get("sun") is None and f.get("eff") is None and "house" not in f and f.get("car") is None
    hist = {f"2026-11-{d:02d}T{h:02d}:00:00+01:00": 1.0 + (h == 17) for d in range(10, 16) for h in range(24)}
    grown = _Eng({"reports": [{}] * 29, "solar_bias": {"clear": 0.73}, "house_hist": hist, "habits": {"need": [18.0, 19.0, 25.0]}}, rt=0.83)
    f = _share_facts(grown)
    assert f["sun"] == 0.73 and f["eff"] == 0.83 and f["car"] == 19 and f["house"].index(max(f["house"])) == 17
    assert _share_facts(_Eng({"reports": [{}] * 29, "solar_bias": {"clear": 0.73}}, pv=False)).get("sun") is None


def test_a_refused_intent_keeps_the_guard_method():
    # an intent refused by the safety check remembers why - under its own name, so status() can still call guarded()
    from energy_pilot.control import Controller
    c = Controller.__new__(Controller)
    c.__dict__.setdefault("_refused", {})["bat"] = (0.0, "why")
    assert callable(c.guarded) and c.guarded() is False
