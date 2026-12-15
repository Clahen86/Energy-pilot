from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot.uselog import UseLog, shares

TZ = ZoneInfo("Europe/Copenhagen")


def test_shares_sun_first_then_battery():
    assert shares({"house": 1000, "ev": 3000, "pv": 2000, "battery": -1000}) == (0.5, 0.25)
    assert shares({"house": 0}) == (0.0, 0.0)


def test_car_charge_is_one_run_with_its_cost_and_sun(tmp_path):
    log = UseLog(tmp_path)
    t = datetime(2026, 12, 11, 1, tzinfo=TZ)
    for i in range(13):  # an hour at 7 kW, half of it from the sun
        log.tick(t + timedelta(minutes=5 * i), {"ev": 7000, "house": 0, "pv": 3500, "grid": 3500}, 2.0, 1.0, "Maxus")
    for i in range(13, 17):  # quiet for 15 minutes: the charge is over
        log.tick(t + timedelta(minutes=5 * i), {"ev": 0, "house": 500, "grid": 500}, 2.0, 1.0, "Maxus")
    r = UseLog(tmp_path).summary()["runs"][0]
    assert r["kind"] == "car" and r["name"] == "Maxus" and r["kwh"] == 7.0 and r["sun"] == 0.5
    assert r["cost"] == 10.5  # 3.5 kWh bought at 2.0 + 3.5 kWh of sun at what selling pays (1.0)


def test_with_a_plug_one_charge_runs_to_unplug_183(tmp_path):
    """#183: a smart charge pausing for cheaper hours is one charge, plug-in to unplug - with its average price."""
    log = UseLog(tmp_path)
    t = datetime(2026, 12, 11, 1, tzinfo=TZ)
    seq = [7000] * 7 + [0] * 12 + [7000] * 7  # 30 min, an hour's pause, 30 min
    for i, w in enumerate(seq):
        log.tick(t + timedelta(minutes=5 * i), {"ev": w, "house": 0, "grid": w, "plug": True}, 2.0, 1.0, "Enyaq")
    assert not log.s["runs"]  # still plugged in
    log.tick(t + timedelta(minutes=5 * len(seq)), {"ev": 0, "house": 0, "plug": False}, 2.0, 1.0, "Enyaq")
    v = log.summary(30, t + timedelta(hours=3))
    r = v["runs"][0]
    assert len(v["runs"]) == 1 and r["kwh"] > 7 and abs(r["avg"] - 2.0) < 0.01 and r["start"].startswith("2026-12-11T01:05")
    assert v["car_month"]["n"] == 1 and abs(v["car_month"]["avg"] - 2.0) < 0.01
    lines = log.csv().strip().split("\n")
    assert lines[0].startswith("kind;name;start;end;kwh;cost;avg_price") and lines[1].startswith("car;Enyaq;")
