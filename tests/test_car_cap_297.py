"""#297: a car without a level sensor never waits for more than its battery holds."""

from energy_pilot import chargers


def test_at_most_is_capped_by_the_battery():
    assert chargers.at_most({"need_kwh": 100, "car_kwh": 60}) == 60
    assert chargers.at_most({"need_kwh": 30, "car_kwh": 60}) == 30
    assert chargers.at_most({"need_kwh": 100}) == 100  # size unknown: the user's number
    assert chargers.at_most({"car_kwh": 60}) == 20  # nothing set: the usual 20 kWh
    assert chargers.at_most({"need_kwh": 100, "car_kwh": "x"}) == 100
    assert chargers.size_kwh({"car_kwh": 60}) == 60 and chargers.size_kwh({}) is None


def test_extra_car_need_uses_the_cap():
    c = {"need_kwh": 100, "car_kwh": 60}
    assert chargers.need(c, {"session_kwh": 10}) == 50


def test_a_charger_learns_what_it_really_gives():
    """#274: a Leaf at 3.7 kW behind a charger with no power set was planned at 7.4 kW."""
    from energy_pilot.evsoc import PowerSeen, charger_kw

    state: dict = {}
    p = PowerSeen(state, "sensor.leaf_power")
    for _ in range(30):
        p.see(True, 3650)
    p.see(True, 0)  # paused: the same session
    assert p.kw() is None
    p.see(False, 0)  # unplugged: the session counts
    assert p.kw() == 3.6
    assert charger_kw({"charger_kw": None}, p.kw()) == 3.6
    assert charger_kw({"charger_kw": 11}, p.kw()) == 3.6  # never more than seen
    assert PowerSeen(state, "sensor.leaf_power").kw() == 3.6  # kept in the learning state
    short = PowerSeen(state, "sensor.other")
    for _ in range(5):
        short.see(True, 7000)
    short.see(False, 0)
    assert short.kw() is None  # under 10 minutes: not a session to go by
