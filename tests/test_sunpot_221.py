"""#221: what the sun could give while it is held back, from an optional light sensor."""

from datetime import datetime, timedelta, timezone

from energy_pilot import sunpot
from energy_pilot.carspeed import decide
from energy_pilot.sunpot import SunPotential

T0 = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
E = "sensor.lux"


def trained(n=20, ratio=0.05, elev=45.0, top=6000):
    """n samples 5 minutes apart at this ratio (W per lux), the sun running free."""
    state = {}
    sp = SunPotential(state)
    sp.see(T0, E, top / ratio, top, elev, False)  # the most the panels gave
    for i in range(1, n):
        sp.see(T0 + timedelta(minutes=5 * i), E, 80000, 80000 * ratio, elev, False)
    return sp, state


def test_learns_every_5_minutes_only_while_free():
    state = {}
    sp = SunPotential(state)
    for i in range(10):  # 30 s rounds: one sample per 5 minutes
        sp.see(T0 + timedelta(seconds=30 * i), E, 80000, 4000, 45, False)
    assert len(state["sunpot"]["b"]["40"]) == 1
    sp.see(T0 + timedelta(minutes=10), E, 80000, 2000, 45, True)  # held back: not learned from
    assert len(state["sunpot"]["b"]["40"]) == 1
    sp.see(T0 + timedelta(minutes=20), E, 80000, 100, 45, False)  # too little sun
    sp.see(T0 + timedelta(minutes=30), E, 80000, 4000, 1, False)  # the sun too low
    assert sum(len(v) for v in state["sunpot"]["b"].values()) == 1


def test_estimate_needs_enough_samples_and_is_capped():
    sp, _ = trained(n=sunpot.MIN_SAMPLES - 1)
    assert sp.potential(80000, 45) is None
    sp, _ = trained(n=sunpot.MIN_SAMPLES + 5)
    assert sp.potential(80000, 45) == 4000  # median ratio 0.05 x 80000 lux
    assert sp.potential(200000, 45) == 6000  # never more than the most the panels gave
    assert sp.potential(80000, 15) is None  # another elevation step: not learned yet


def test_median_ignores_odd_samples():
    sp, state = trained(n=20)
    state["sunpot"]["b"]["40"] += [5.0, 0.0001, 9.0]  # a shadow on the sensor, a cloud's edge
    assert abs(sp.potential(80000, 45) - 4000) < 1


def test_held_back_only_while_limited():
    sp, _ = trained()
    t = T0 + timedelta(hours=2)
    sp.see(t, E, 80000, 1500, 45, True)  # selling stopped: the panels give only 1.5 kW
    assert sp.now["potential_w"] == 4000 and sp.now["held_back_w"] == 2500
    assert sp.usable_w(t.timestamp()) == 2000  # 80 %
    assert sp.shown(t.timestamp()) == {"potential_w": 4000, "pv_w": 1500, "held_back_w": 2500}
    assert sp.usable_w(t.timestamp() + 300) == 0  # old: not used
    sp.see(t + timedelta(seconds=30), E, 80000, 1500, 45, False)  # free again
    assert sp.usable_w((t + timedelta(seconds=30)).timestamp()) == 0 and sp.shown((t + timedelta(seconds=30)).timestamp()) is None


def test_not_trained_or_no_sensor_changes_nothing():
    state = {}
    sp = SunPotential(state)
    sp.see(T0, None, 80000, 1500, 45, True)
    assert sp.usable_w(T0.timestamp()) == 0 and sp.shown(T0.timestamp()) is None and "sunpot" not in state
    sp.see(T0, E, 80000, 1500, 45, True)  # a sensor, nothing learned yet
    assert sp.usable_w(T0.timestamp()) == 0 and sp.shown(T0.timestamp()) is None


def test_another_sensor_starts_again():
    sp, state = trained()
    sp.see(T0 + timedelta(hours=3), "sensor.wm2", 800, 4000, 45, False)
    assert state["sunpot"]["entity"] == "sensor.wm2" and sum(len(v) for v in state["sunpot"]["b"].values()) <= 1


def test_info_for_the_diagnostics():
    sp, _ = trained()
    i = sp.info()
    assert i["entity"] == E and i["buckets"]["40"]["n"] == 20 and i["buckets"]["40"]["used"] and i["top_w"] == 6000


S = {"charger_kw": 11, "charger_phases": 3, "ev_mode": "solar"}


def flow(pv, house=500):
    return {"pv": pv, "house": house, "battery": 0, "plug": True, "grid": 0, "ev": 0}


def test_car_on_sun_only_starts_on_the_held_back_sun():
    # curtailed: the panels give just the house - no surplus seen
    assert not decide(flow(600), S, planned=True, manual=False, need_kwh=20, sun_was_on=False)["charge"]
    d = decide(flow(600), {**S, "sun_held_w": 5000}, planned=True, manual=False, need_kwh=20, sun_was_on=False)
    assert d["charge"] and d["sun"] and d["current"] == 7  # (600-500+5000)/690 = 7.4


def test_car_unchanged_without_held_back_sun():
    for extra in ({}, {"sun_held_w": 0}, {"sun_held_w": None}):
        d = decide(flow(8000), {**S, **extra}, planned=False, manual=False, need_kwh=20, sun_was_on=False)
        assert d["current"] == 10  # (8000-500)/690


def test_role_only_when_chosen_and_light_units():
    from energy_pilot.overview import Overview

    class HA:
        states = {"sensor.lux": {"state": "50000", "attributes": {"unit_of_measurement": "lx", "device_class": "illuminance"}},
                  "sensor.rad": {"state": "700", "attributes": {"unit_of_measurement": "W/m²"}},
                  "sensor.temp": {"state": "20", "attributes": {"unit_of_measurement": "°C", "device_class": "temperature"}}}
        config = {}

    ov = Overview.__new__(Overview)
    ov.ha, ov.settings, ov.detected = HA(), {}, {}
    assert ov.role("light_sensor") is None  # never guessed
    ov.settings = {"roles": {"light_sensor": "sensor.lux"}}
    assert ov.role("light_sensor") == "sensor.lux"
    ids = {r["entity_id"] for r in ov.candidates()["light_sensor"]}
    assert ids == {"sensor.lux", "sensor.rad"}


def test_water_heater_boosts_on_the_held_back_sun():
    import asyncio

    from energy_pilot.things import Things
    from test_heater_sun import HA as HeaterHA

    t = {"id": "h1", "kind": "heater", "temp": "water_heater.vvb"}
    t0 = datetime(2026, 6, 1, 12, 0)
    for held, boosted in ((0.0, False), (2000.0, True)):
        th, ha = Things({}), HeaterHA()
        th.sun_held_w = held
        for i in range(12):  # selling stopped: nothing goes out (grid 0) - only the held back sun is there
            asyncio.run(th._sun_boost(ha, t, t0 + timedelta(seconds=30 * i), 0.5, -0.1, 0, True))
        assert bool(ha.calls) is boosted
