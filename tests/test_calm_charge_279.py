"""#279: a battery whose charge power Energy Pilot sets charges calmly over cheap quarters at nearly the same price,
not in a few at full power; one that only turns charging on and off charges as before."""
from datetime import datetime, timedelta, timezone

from energy_pilot.engine import Battery, Hour, plan_battery

T0 = datetime(2026, 12, 22, 0, 0, tzinfo=timezone.utc)
# three cheap hours in quarters, the prices a few per cent apart (Belgium), then dear quarters
NIGHT = [0.100, 0.104, 0.097, 0.102, 0.099, 0.105, 0.098, 0.101, 0.103, 0.096, 0.100, 0.102]


def _hours():
    q = [Hour(T0 + timedelta(minutes=15 * i), price=p, sell=0.0, house=0.05, sun=0.0, length=0.25) for i, p in enumerate(NIGHT)]
    return q + [Hour(T0 + timedelta(minutes=15 * (12 + i)), price=0.30, sell=0.0, house=0.05, sun=0.0, length=0.25) for i in range(12)]


def _kw(plan):
    return [(s.soc_end - s.soc_start) / 100 * 10 / 0.25 for s in plan.steps[:12] if s.action == "charge_grid"]


def _battery(calm):
    return Battery(capacity_kwh=10, max_charge_kw=5, min_soc=10, efficiency=0.9, grid_max_soc=95, calm=calm,
                   at=((T0 + timedelta(hours=3), 60.0),))


def test_calm_spreads_the_charge():
    calm, hard = _kw(plan_battery(_hours(), 30.0, _battery(True))), _kw(plan_battery(_hours(), 30.0, _battery(False)))
    assert len(calm) >= 8 and max(calm) <= 3.0
    assert len(hard) < len(calm) and max(hard) > max(calm)


def test_calm_still_reaches_the_target():
    p = plan_battery(_hours(), 30.0, _battery(True))
    assert p.steps[11].soc_end >= 60.0 - 1e-6


def test_clearly_cheaper_slot_still_wins():
    h = _hours()
    h[5] = Hour(h[5].start, price=0.02, sell=0.0, house=0.05, sun=0.0, length=0.25)
    p = plan_battery(h, 30.0, _battery(True))
    k = [(s.soc_end - s.soc_start) for s in p.steps[:12]]
    assert k[5] == max(k)


def test_only_profiles_that_set_the_power():
    from types import SimpleNamespace

    from energy_pilot import adapters
    from energy_pilot.control import Controller

    def calm(key):
        c = SimpleNamespace(profile_steps=lambda part="battery": adapters.PROFILES[key])
        return Controller.sets_charge_power(c)
    assert calm("huawei_solar")
    onoff = [k for k, p in adapters.PROFILES.items() if isinstance(p, dict) and p.get("charge")
             and not any(x in str(p["charge"]) for x in ("{power_w}", "{power_kw}", "{rate}", "{charge_a}"))]
    assert onoff and not calm(onoff[0])
