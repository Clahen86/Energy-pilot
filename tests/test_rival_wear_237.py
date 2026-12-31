"""Battery wear counted alike on both sides of the own-plan comparison (#237)."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot.engine import Battery
from energy_pilot.rival import Rival, compare

TZ = ZoneInfo("Europe/Copenhagen")


def _bat(wear=0.0175):
    return Battery(capacity_kwh=20, min_soc=10, max_charge_kw=5, max_discharge_kw=5, efficiency=1.0, wear=wear)


def _price(t):
    return 0.10 if t.hour < 6 else 0.40 if 17 <= t.hour < 21 else 0.25


def _day(moved_kwh=None):
    """The house uses 0.5 kW; the own plan's battery moved moved_kwh in and out over the day (None: not measured)."""
    slots, t0 = {}, datetime(2026, 12, 10, tzinfo=TZ)
    for i in range(96):
        t = t0 + timedelta(minutes=15 * i)
        use = 0.5 * 0.25
        s = {"h": 0.25, "use": use, "sun": 0.0, "pw": _price(t) * 0.25, "sw": 0.0, "cost": use * _price(t)}
        if moved_kwh is not None:
            s.update({"bin": moved_kwh / 2 / 96, "bout": moved_kwh / 2 / 96, "bh": 0.25})
        slots[t.isoformat()] = s
    return {"day": "2026-12-10", "slots": slots, "shadow": True, "soc0": 50, "soc1": 50}


def test_own_side_pays_the_same_wear():
    r = compare(_day(98.8), _bat())
    assert r["wear"] == "both"
    assert abs(r["own_kwh"] - 98.8) < 0.1
    assert abs(r["own_wear"] - 1.73) < 0.01  # 98.8 kWh x 0.0175
    plain = compare(_day(0.0), _bat())
    assert abs((r["own"] - plain["own"]) - 1.73) < 0.01  # the own bill now carries its wear


def test_ep_wear_matches_its_moves():
    r = compare(_day(0.0), _bat())
    assert r["ep_kwh"] > 0  # the plan moves the battery: cheap night into the dear evening
    assert abs(r["ep_wear"] - r["ep_kwh"] * 0.0175) < 0.02


def test_not_measured_leaves_wear_out_of_both():
    worn, idle = compare(_day(None), _bat()), compare(_day(0.0), _bat())
    assert worn["wear"] == "none" and worn["own_wear"] == 0 and worn["ep_wear"] == 0
    assert idle["wear"] == "both" and idle["ep_wear"] > 0
    # the same plan, its wear taken out of its bill: Energy Pilot's side is cheaper by that wear (its edge counted 0.8)
    assert worn["own"] == idle["own"]
    assert abs((worn["diff"] - idle["diff"]) - idle["ep_wear"] * 0.8) < 0.03


def test_tick_measures_battery_and_summary_totals(tmp_path):
    r, b = Rival(tmp_path), _bat()
    t = datetime(2026, 12, 10, 0, 0, tzinfo=TZ)
    while t < datetime(2026, 12, 11, 0, 2, tzinfo=TZ):
        batt = 2000 if t.hour < 6 else -1000 if 17 <= t.hour < 21 else 0  # charging at night, out in the evening
        flow = {"soc": 50, "grid": 500 + batt, "house": 500, "pv": 0, "battery": batt}
        r.tick(t, flow, _price(t), 0.0, True, b)
        t += timedelta(minutes=1)
    s = r.summary()
    day = s["last"][0]
    assert day["wear"] == "both" and abs(day["own_kwh"] - 16.0) < 0.3  # 12 kWh in + 4 kWh out
    assert s["wear_days"] == 1 and s["own_wear"] == day["own_wear"] and s["ep_wear"] == day["ep_wear"]
