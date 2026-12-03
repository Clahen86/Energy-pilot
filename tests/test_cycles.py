"""The round trip from whole charges and discharges, matched point by point (cycles.py)."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot.cycles import CycleMeter
from energy_pilot.engine import Battery, Hour, plan_battery

SHARE = 0.85  # of what the battery gives, this reaches the house


def _day(m: CycleMeter, t: float, soc_lo: int = 40, soc_hi: int = 75, house: float = 700.0, pv: float = 0.0) -> float:
    """An evening and a night: still (the house's level is seen), charge soc_lo->soc_hi, still, discharge back."""
    for _ in range(60):  # 30 minutes still: the house on the grid
        m.see(t, {"grid": house, "battery": 0, "soc": soc_lo, "pv": 0}, lambda w: SHARE)
        t += 30
    soc = soc_lo
    while soc < soc_hi:  # 3.3 kW from the grid into the battery (3.0 kW on its own meter), a point every 150 s
        for _ in range(5):
            m.see(t, {"grid": house + 3300, "battery": 3000, "soc": soc, "pv": pv}, lambda w: SHARE)
            t += 30
        soc += 1
    for _ in range(60):
        m.see(t, {"grid": house, "battery": 0, "soc": soc, "pv": 0}, lambda w: SHARE)
        t += 30
    while soc > soc_lo:  # 1.0 kW out on the battery's meter, a point every 450 s: 0.125 kWh, 0.106 reaches the house
        for _ in range(15):
            m.see(t, {"grid": 0, "battery": -1000, "soc": soc, "pv": 0}, lambda w: SHARE)
            t += 30
        soc -= 1
    return t


def test_round_trip_from_matched_points():
    m = CycleMeter({})
    t = datetime(2026, 12, 1, 18).timestamp()
    for d in range(5):
        _day(m, t + d * 86400)
    e = m.estimate()
    # in: 3.3 kW x 150 s = 0.1375 kWh a point; out: 1.0 kW x 450 s x 0.85 = 0.10625 -> 0.773
    assert e["points"] >= 30 and e["days"] == 5
    assert abs(e["rt"] - 0.10625 / 0.1375) < 0.01
    assert m.round_trip() == e["rt"]


def test_not_used_before_enough_days():
    m = CycleMeter({})
    t = datetime(2026, 12, 1, 18).timestamp()
    for d in range(3):
        _day(m, t + d * 86400)
    assert m.estimate()["rt"] is None and m.round_trip() is None


def test_sun_spoils_the_point():
    m = CycleMeter({})
    t = datetime(2026, 12, 1, 18).timestamp()
    for d in range(5):
        _day(m, t + d * 86400, pv=500)  # the sun moves the grid while charging: no charge point counts
    assert not m.s["in"]


def test_last_good_number_is_kept():
    st: dict = {}
    m = CycleMeter(st)
    t = datetime(2026, 12, 1, 18).timestamp()
    for d in range(5):
        _day(m, t + d * 86400)
    rt = m.round_trip()
    st["cycles"]["in"] = {}  # the points roll away (say, a new battery range)
    assert CycleMeter(st).round_trip() == rt


def test_grid_charge_for_a_real_gain():
    # 8 % saved after the loss and the wear: worth buying now (the old 10 % held it back)
    t0 = datetime(2026, 12, 4, 11, tzinfo=ZoneInfo("Europe/Copenhagen"))
    b = Battery(capacity_kwh=10, min_soc=10, grid_charge=True, efficiency=0.886, wear=0.027)
    buy = 7.28 / 1.08 * 0.886 - 0.06
    hours = [Hour(t0, buy, 0.0, 0.5, 0.0)] + [Hour(t0 + timedelta(hours=i), 7.28, 0.0, 1.5, 0.0) for i in range(1, 7)]
    assert plan_battery(hours, 50, b, end_value=1.0).steps[0].action == "charge_grid"


def test_house_level_changing_over_the_night():
    # 900 W before the charge, 600 W after: each point takes off the level in between, not the one before
    m = CycleMeter({})
    t = datetime(2026, 12, 1, 23).timestamp()
    for _ in range(40):
        m.see(t, {"grid": 900, "battery": 0, "soc": 40, "pv": 0}, lambda w: SHARE)
        t += 30
    soc, start = 40, t
    while soc < 60:
        for _ in range(5):
            house = 900 - 300 * (t - start) / (20 * 150)  # falls from 900 to 600 W over the charge
            m.see(t, {"grid": house + 3300, "battery": 3000, "soc": soc, "pv": 0}, lambda w: SHARE)
            t += 30
        soc += 1
    for _ in range(40):
        m.see(t, {"grid": 600, "battery": 0, "soc": soc, "pv": 0}, lambda w: SHARE)
        t += 30
    vals = [v[0] for rows in m.s["in"].values() for v in rows]
    assert vals and all(abs(v - 0.1375) < 0.004 for v in vals)


def _five_days(m, share=SHARE):
    t = datetime(2026, 12, 1, 18).timestamp()
    for d in range(6):
        _day(m, t + d * 86400)
    return m


def test_target_without_time_zone_doesnt_crash():
    # #102: a storm time without its zone ("2026-12-04T06:00") against the plan's slots with one
    from energy_pilot.engine import target_levels

    t0 = datetime(2026, 12, 4, 0, tzinfo=ZoneInfo("Europe/Copenhagen"))
    hours = [Hour(t0 + timedelta(hours=i), 2.0, 0.0, 0.5, 0.0) for i in range(12)]
    req = target_levels(hours, (), ((datetime(2026, 12, 4, 6), 90.0), ("junk", 50)))
    assert req == {6: 90.0}


def test_self_check_far_from_the_jumps():
    m = _five_days(CycleMeter({}))
    m.other = lambda: 0.90  # the jumps say 0.90, the points 0.77: one of them is wrong - not used
    e = m.estimate()
    assert e["check"] == "apart" and e["rt"] is None
    m.other = lambda: 0.80
    assert m.estimate()["check"] is None


def test_self_check_drift_between_old_and_new_days():
    global SHARE
    m = CycleMeter({})
    t = datetime(2026, 12, 1, 18).timestamp()
    for d in range(3):
        _day(m, t + d * 86400)
    SHARE = 0.95  # a sensor changed: the newer days give much more out
    try:
        for d in range(3, 6):
            _day(m, t + d * 86400)
    finally:
        SHARE = 0.85
    e = m.estimate()
    assert e["check"] in ("drift", "spread") and e["rt"] is None
