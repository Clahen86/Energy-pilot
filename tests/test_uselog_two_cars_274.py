"""#274: two chargers - each its own charge, with its car's name. With one counter the Leaf's power ran into the
Polestar's charge, and it ended only when the Polestar was unplugged: 212 kWh over two days, as "Elbil"."""
from datetime import datetime, timedelta

from energy_pilot.uselog import UseLog

FLOW = {"house": 500, "pv": 0, "battery": 0}


def _run(log, t, minutes, polestar_w, leaf_w, p_plug=True, l_plug=True):
    for _ in range(minutes):
        t += timedelta(minutes=1)
        log.tick_all(t, {**FLOW, "ev": polestar_w + leaf_w}, 1.0, 0.5,
                     [("car", "Polestar 4", polestar_w, p_plug), ("car2", "Nissan Leaf", leaf_w, l_plug)])
    return t


def test_each_charger_its_own_charge(tmp_path):
    log = UseLog(tmp_path)
    t = datetime(2026, 12, 25, 1, 0)
    log.tick_all(t, FLOW, 1.0, 0.5, [])
    t = _run(log, t, 120, 0, 3700)  # the Leaf from 01 to 03
    t = _run(log, t, 120, 11000, 0)  # then the Polestar
    t = _run(log, t, 1, 0, 0, l_plug=False)  # the Leaf taken out: its charge is over
    t = _run(log, t, 1, 0, 0, p_plug=False)
    runs = {r["name"]: r for r in log.s["runs"]}
    assert set(runs) == {"Polestar 4", "Nissan Leaf"}
    assert abs(runs["Nissan Leaf"]["kwh"] - 7.4) < 0.1 and abs(runs["Polestar 4"]["kwh"] - 22.0) < 0.2
    m = log.summary(30, t)["car_month"]
    assert m["n"] == 2 and set(m["by"]) == {"Polestar 4", "Nissan Leaf"} and m["by"]["Nissan Leaf"]["n"] == 1


def test_one_charger_as_before(tmp_path):
    log = UseLog(tmp_path)
    t = datetime(2026, 12, 25, 1, 0)
    log.tick(t, {**FLOW, "ev": 0, "plug": True}, 1.0, 0.5, "Model Y")
    for _ in range(60):
        t += timedelta(minutes=1)
        log.tick(t, {**FLOW, "ev": 7400, "plug": True}, 1.0, 0.5, "Model Y")
    log.tick(t + timedelta(minutes=1), {**FLOW, "ev": 0, "plug": False}, 1.0, 0.5, "Model Y")
    (r,) = log.s["runs"]
    assert r["name"] == "Model Y" and abs(r["kwh"] - 7.4) < 0.1
    assert "by" not in log.summary(30, t)["car_month"]  # one car: no split
