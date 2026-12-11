"""Your own plan against Energy Pilot's, in shadow (rival.py)."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot.engine import Battery
from energy_pilot.rival import Rival, compare

TZ = ZoneInfo("Europe/London")


def _bat():
    return Battery(capacity_kwh=10, min_soc=10, max_charge_kw=3, max_discharge_kw=3, efficiency=0.9)


def _day(own_charges_at_peak: bool):
    """A day: cheap night (0.10), dear evening (0.40); the house uses 0.5 kW. The own plan either does nothing
    (battery idle at 50 %) - Energy Pilot should beat it - or nothing at all is better."""
    slots, t0 = {}, datetime(2026, 12, 10, tzinfo=TZ)
    for i in range(96):
        t = t0 + timedelta(minutes=15 * i)
        price = 0.10 if t.hour < 6 else 0.40 if 17 <= t.hour < 21 else 0.25
        use = 0.5 * 0.25
        slots[t.isoformat()] = {"h": 0.25, "use": use, "sun": 0.0, "pw": price * 0.25, "sw": 0.0, "cost": use * price}
    return {"day": "2026-12-10", "slots": slots, "shadow": True, "soc0": 50, "soc1": 50}


def test_ep_beats_an_idle_battery():
    r = compare(_day(False), _bat())
    assert r and r["diff"] > 0 and r["ep"] < r["own"]


def test_not_whole_or_not_shadow():
    d = _day(False)
    assert compare({**d, "shadow": False}, _bat()) is None
    assert compare({**d, "slots": dict(list(d["slots"].items())[:50])}, _bat()) is None


def test_tick_closes_day(tmp_path):
    r, b = Rival(tmp_path), _bat()
    t = datetime(2026, 12, 10, 0, 0, tzinfo=TZ)
    flow = {"soc": 50, "grid": 500, "house": 500, "pv": 0, "battery": 0}
    while t < datetime(2026, 12, 11, 0, 2, tzinfo=TZ):
        r.tick(t, flow, 0.10 if t.hour < 6 else 0.40 if 17 <= t.hour < 21 else 0.25, 0.0, True, b)
        t += timedelta(minutes=1)
    s = r.summary()
    assert s and s["days"] == 1 and s["diff"] > 0
    assert (tmp_path / "energy_pilot_rival.json").exists()
