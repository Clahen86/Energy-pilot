"""The battery's own kWh counters (0.127): found, trusted only once they agree with its power, let go when they don't;
the ledger from them, set right by the battery's level; the round trip leaning on what is measured."""

from datetime import datetime, timedelta, timezone

from energy_pilot import battcount
from energy_pilot.acsteps import AcSteps
from energy_pilot.ledger import Ledger

T = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)


def _reg(eid, dev="inv", tk=None):
    return {"entity_id": eid, "device_id": dev, "translation_key": tk, "platform": "x"}


def _st(v, unit="kWh"):
    return {"state": str(v), "attributes": {"unit_of_measurement": unit, "state_class": "total_increasing"}}


def test_found_by_their_own_names_on_the_batterys_device():
    reg = [_reg("sensor.growatt_sph_battery_state_of_charge"), _reg("sensor.growatt_sph_battery_energy_in"),
           _reg("sensor.growatt_sph_battery_energy_out"), _reg("sensor.growatt_sph_battery_charge_power"),
           _reg("sensor.other_battery_energy_in", dev="other")]
    states = {r["entity_id"]: _st(1) for r in reg}
    states["sensor.growatt_sph_battery_charge_power"] = {"state": "100", "attributes": {"unit_of_measurement": "W"}}
    got = battcount.candidates(reg, states, "sensor.growatt_sph_battery_state_of_charge")
    assert got == {"in": "sensor.growatt_sph_battery_energy_in", "out": "sensor.growatt_sph_battery_energy_out",
                   "source": "inverter", "daily": [False, False]}


def test_deye_lifetime_before_today_and_german_names():
    reg = [_reg("sensor.inverter_battery"), _reg("sensor.inverter_today_s_battery_charge"),
           _reg("sensor.inverter_total_battery_charge"), _reg("sensor.inverter_today_s_battery_discharge"),
           _reg("sensor.inverter_total_battery_discharge")]
    states = {r["entity_id"]: _st(5) for r in reg}
    got = battcount.candidates(reg, states, "sensor.inverter_battery")
    assert got["in"] == "sensor.inverter_total_battery_charge" and got["out"] == "sensor.inverter_total_battery_discharge"
    de = [_reg("sensor.wr_batterie"), _reg("sensor.wr_gesamt_batterieladung"), _reg("sensor.wr_gesamt_batterieentladung")]
    got = battcount.candidates(de, {r["entity_id"]: _st(5) for r in de}, "sensor.wr_batterie")
    assert got["in"] == "sensor.wr_gesamt_batterieladung" and got["out"] == "sensor.wr_gesamt_batterieentladung"


def test_the_energy_dashboards_battery_first():
    states = {"sensor.a_in": _st(1), "sensor.a_out": _st(1)}
    got = battcount.candidates([], states, None, {"stat_energy_to": "sensor.a_in", "stat_energy_from": "sensor.a_out"})
    assert got["source"] == "energy" and got["in"] == "sensor.a_in"


def _drive(bc, states, seq, t0=0.0):
    """seq: (battery watts, minutes) - the counters move as the power says (ratio: counter/power)."""
    t, got = t0, []
    for w, mins, ratio in seq:
        for _ in range(mins):
            t += 60
            kwh = abs(w) / 1000 / 60 * ratio
            key = "sensor.b_in" if w > 0 else "sensor.b_out"
            states[key] = _st(float(states[key]["state"]) + kwh)
            got.append(bc.step(states, w, t, 3.0))
    return t, got


def test_trusted_only_after_they_agree_and_let_go_when_they_dont():
    state, states = {}, {"sensor.b_in": _st(10), "sensor.b_out": _st(10)}
    bc = battcount.BatteryCounters(state)
    bc.use({"in": "sensor.b_in", "out": "sensor.b_out", "source": "inverter"})
    t, got = _drive(bc, states, [(2000, 60, 0.95), (-2000, 60, 1.0)])  # 2 kWh each way: 4 windows each
    assert bc.verified and got[-1] is not None
    assert abs(got[-1][1] - 2 / 60) < 1e-6  # out, measured by the counter
    # a counter that stops counting while the battery charges: let go at once
    for _ in range(20):
        t += 60
        bc.step(states, 2000, t, 3.0)
    assert not bc.verified


def test_a_jump_no_battery_can_make_is_never_used():
    state, states = {}, {"sensor.b_in": _st(10), "sensor.b_out": _st(10)}
    bc = battcount.BatteryCounters(state)
    bc.use({"in": "sensor.b_in", "out": "sensor.b_out", "source": "inverter"})
    bc.step(states, 0, 0.0, 3.0)
    states["sensor.b_in"] = _st(500)  # someone reset/rescaled it
    assert bc.step(states, 0, 60.0, 3.0) is None


def test_a_daily_counter_at_midnight():
    state, states = {}, {"sensor.b_in": _st(12.0), "sensor.b_out": _st(9.0)}
    bc = battcount.BatteryCounters(state)
    bc.use({"in": "sensor.b_in", "out": "sensor.b_out", "source": "inverter", "daily": True})
    state["batt_counters"]["verified"] = True
    bc.step(states, 0, 0.0, 3.0)
    states["sensor.b_in"], states["sensor.b_out"] = _st(0.02), _st(0.0)
    assert bc.step(states, 1200, 60.0, 3.0) is None  # the step it starts over in isn't used
    states["sensor.b_in"] = _st(0.04)
    assert bc.step(states, 1200, 120.0, 3.0) == (0.02, 0.0)  # and then on as before


def test_the_ledger_from_the_counters(tmp_path):
    led = Ledger(tmp_path)
    flow = {"battery": 1900, "pv": 0, "house": 300, "soc": 50}
    led.tick(T, flow, 1.5, 0.5, 10, 10, 1.0, counted=(0.0, 0.0))
    led.tick(T + timedelta(minutes=1), flow, 1.5, 0.5, 10, 10, 1.0, counted=(0.04, 0.0))  # the counter, not 1.9 kW
    assert round(led.state["stored_kwh"], 3) == 0.04 and led.summary(T)["measured"] == "counters"


def test_power_that_was_there_before_is_taken_in_as_estimated(tmp_path):
    led = Ledger(tmp_path)
    led.state.update(stored_kwh=0.5, stored_cost=1.0)
    idle = {"battery": 0, "pv": 0, "house": 300, "soc": 32, "grid": 300}
    t = T
    led.tick(t, idle, 1.9, 0.5, 12, 10, 0.9)
    for _ in range(31):
        t += timedelta(minutes=1)
        led.tick(t, idle, 1.9, 0.5, 12, 10, 0.9)
    s = led.summary(t)
    assert abs(s["stored_kwh"] - 0.22 * 12) < 0.01  # (32 - 10) % of 12 kWh: all that is above the floor
    assert abs(s["avg_cost"] - 2.0) < 0.01 and abs(s["est_kwh"] - (2.64 - 0.5)) < 0.01  # at what was in it, estimated


def test_never_estimated_while_it_charges(tmp_path):
    led = Ledger(tmp_path)
    led.state.update(stored_kwh=0.5, stored_cost=1.0)
    t = T
    for _ in range(40):
        t += timedelta(minutes=1)
        led.tick(t, {"battery": 2000, "pv": 0, "house": 0, "soc": 80}, 1.9, 0.5, 12, 10, 0.9)
    assert led.summary(t)["est_kwh"] == 0.0


def test_the_round_trip_leans_on_the_measured_one():
    st = {}
    ac = AcSteps(st)
    pp = (0.12, 0.12, 20)  # the learner's kWh per point both ways
    assert ac.blended(0.95, pp) == 0.95  # no jumps yet
    ac.s.update({"in": [[0.98, 1500]] * 6, "out": [[0.828, 1500]] * 6})
    got = ac.blended(0.95, pp)
    assert 0.89 < got < 0.92  # 6 jumps: about 43 % of the way to 84.5 %
    ac.s.update({"in": [[0.98, 1500]] * 40, "out": [[0.5, 1500]] * 40})
    assert ac.blended(0.95, pp) == 0.75  # never below 75 %, whatever the jumps say
    ac.s.update({"in": [[1.0, 1500]] * 40, "out": [[1.0, 1500]] * 40})
    assert ac.blended(0.95, pp) == 0.95  # 1:1 jumps are a worked-out grid: not measured, not used


def test_the_cheapest_hour_is_the_cheapest():
    rows = [{"t": "2026-11-29T01:00:00+01:00", "price": 1.533}, {"t": "2026-11-29T05:00:00+01:00", "price": 1.475},
            {"t": "2026-11-29T04:00:00+01:00", "price": 1.516}]
    cheapest = sorted(sorted(rows, key=lambda h: h["t"]), key=lambda h: h["price"])[:3]
    assert cheapest[0]["t"].startswith("2026-11-29T05")


def test_a_battery_side_counter_gets_no_loss_on_top(tmp_path):
    led = Ledger(tmp_path)
    flow = {"battery": 2000, "pv": 0, "house": 0, "soc": 50, "grid": 2000}
    led.tick(T, flow, 1.0, 0.5, 10, 10, 0.81, counted=(0.0, 0.0))
    led.tick(T + timedelta(minutes=1), flow, 1.0, 0.5, 10, 10, 0.81, counted=(0.9, 0.0))
    assert round(led.state["stored_kwh"], 3) == 0.9  # what went into the battery, as counted
    assert round(led.state["stored_cost"], 3) == 1.0  # it took 1 kWh from the grid (0.9 / sqrt 0.81)


def test_a_higher_reserve_keeps_the_cost(tmp_path):
    led = Ledger(tmp_path)
    led.state.update(stored_kwh=4.0, stored_cost=8.0)
    idle = {"battery": 0, "pv": 0, "house": 300, "soc": 50, "grid": 300}
    t = T
    for _ in range(10):
        t += timedelta(minutes=1)
        led.tick(t, idle, 1.9, 0.5, 10, 30, 0.9)  # min_soc 10 -> 30
    assert led.state["stored_kwh"] == 4.0 and led.state["stored_cost"] == 8.0


def test_counted_from_the_power_set_right_by_the_counters():
    state, states = {}, {"sensor.b_in": _st(10), "sensor.b_out": _st(10)}
    bc = battcount.BatteryCounters(state)
    bc.use({"in": "sensor.b_in", "out": "sensor.b_out", "source": "inverter"})
    _drive(bc, states, [(2000, 60, 0.9), (-2000, 60, 1.1)])
    assert bc.verified and abs(state["batt_counters"]["ratio_in"] - 0.9) < 0.01
    t = 10_000.0
    bc.step(states, 2000, t, 3.0)
    got = bc.step(states, 2000, t + 60, 3.0)  # a counter in tenths stands still for minutes: never a hole
    assert abs(got[0] - 0.9 * 2 / 60) < 1e-4 and got[1] == 0.0


def test_a_drop_midday_is_not_a_new_day():
    state, states = {}, {"sensor.b_in": _st(12.0), "sensor.b_out": _st(9.0)}
    bc = battcount.BatteryCounters(state)
    bc.use({"in": "sensor.b_in", "out": "sensor.b_out", "source": "inverter", "daily": [True, True]})
    state["batt_counters"]["verified"] = True
    import time
    noon = time.mktime((2026, 11, 29, 12, 0, 0, 0, 0, -1))
    bc.step(states, 0, noon, 3.0)
    states["sensor.b_in"] = _st(5.0)
    assert bc.step(states, 0, noon + 60, 3.0) is None  # a daily counter going back: that step isn't used
    lifetime = battcount.BatteryCounters({})
    lifetime.use({"in": "sensor.c_in", "out": "sensor.c_out", "source": "inverter", "daily": [False, False]})
    lifetime.s["verified"] = True
    states.update({"sensor.c_in": _st(50.0), "sensor.c_out": _st(40.0)})
    lifetime.step(states, 0, noon, 3.0)
    states["sensor.c_in"] = _st(45.0)
    assert lifetime.step(states, 0, noon + 60, 3.0) is None and not lifetime.verified  # a lifetime one: let go


def test_a_reserve_raised_to_the_level_keeps_the_cost(tmp_path):
    led = Ledger(tmp_path)
    led.state.update(stored_kwh=4.0, stored_cost=8.0)
    idle = {"battery": 0, "pv": 0, "house": 300, "soc": 50, "grid": 300}
    t = T
    for _ in range(10):
        t += timedelta(minutes=1)
        led.tick(t, idle, 1.9, 0.5, 10, 50, 0.9)  # the reserve set to the level now: nothing was used
    assert led.state["stored_cost"] == 8.0


def test_no_price_for_a_while_starts_the_half_hour_again(tmp_path):
    led = Ledger(tmp_path)
    led.state.update(stored_kwh=0.5, stored_cost=1.0)
    idle = {"battery": 0, "pv": 0, "house": 300, "soc": 32, "grid": 300}
    t = T
    for i in range(40):
        t += timedelta(minutes=1)
        led.tick(t, idle, None if 10 <= i < 30 else 1.9, 0.5, 12, 10, 0.9)
    assert led.summary(t)["est_kwh"] == 0.0  # 10 + 10 minutes seen, not 30 in a row


def test_unitless_or_infinite_is_no_counter():
    assert battcount._kwh({"state": "12", "attributes": {}}) is None
    assert battcount._kwh({"state": "inf", "attributes": {"unit_of_measurement": "kWh"}}) is None
    reg = [_reg("sensor.x_battery"), _reg("sensor.x_pv_battery_charge"), _reg("sensor.x_battery_discharge_total")]
    assert battcount.candidates(reg, {r["entity_id"]: _st(3) for r in reg}, "sensor.x_battery") == {}
