"""Discharging covers all of the house (the inverter can't give a little and buy the rest) - the plan must count it so.

A real day (1 Dec 2026, DK1, quarter hours): about 2.4 kr all day, 3.1-3.4 kr from 17 to 21. The plan used to nibble a
step of 0.1 kWh in many day quarters where the house took 0.25; really the battery covered all of it and ran empty at
19, buying the dear evening from the grid."""

import json
from datetime import datetime, timedelta

from energy_pilot.engine import Battery, Hour, carried_out, plan_battery

DAY = [  # (hour, house kWh, sun kWh, the four quarter prices)
    (7, .88, 0, [2.28, 2.314, 2.372, 2.457]), (8, .79, .02, [2.346, 2.373, 2.36, 2.363]),
    (9, .766, .12, [2.487, 2.419, 2.392, 2.387]), (10, .975, .23, [2.45, 2.482, 2.416, 2.404]),
    (11, 1.023, .35, [2.438, 2.48, 2.4, 2.492]), (12, .957, .39, [2.381, 2.41, 2.388, 2.38]),
    (13, .978, .28, [2.394, 2.419, 2.419, 2.448]), (14, 1.05, .16, [2.391, 2.407, 2.436, 2.506]),
    (15, 1.169, .03, [2.441, 2.445, 2.438, 2.51]), (16, 1.642, 0, [2.436, 2.436, 2.523, 2.504]),
    (17, 2.337, 0, [3.369, 3.406, 3.412, 3.409]), (18, 1.189, 0, [3.354, 3.303, 3.302, 3.256]),
    (19, 1.045, 0, [3.254, 3.235, 3.225, 3.204]), (20, 1.194, 0, [3.204, 3.178, 3.1, 3.055]),
    (21, 1.186, 0, [2.174, 2.121, 2.093, 2.052]), (22, 1.123, 0, [2.022, 1.961, 1.961, 1.801]),
    (23, .912, 0, [2.009, 1.889, 1.934, 1.764]),
]


def _hours():
    t0 = datetime(2026, 12, 1)
    return [Hour(t0 + timedelta(hours=hh, minutes=15 * k), q, 0.0, house / 4, sun / 4, 0.25)
            for hh, house, sun, qs in DAY for k, q in enumerate(qs)]


B = Battery(capacity_kwh=10, max_charge_kw=3, max_discharge_kw=3, min_soc=10, grid_max_soc=95, efficiency=0.9)


def test_every_discharge_covers_the_whole_house():
    hours = _hours()
    p = plan_battery(hours, 93, B, end_value=1.6)
    for s, h in zip(p.steps, hours):
        if s.action == "discharge":
            assert s.grid_kwh <= 1e-6 or s.soc_end <= B.min_soc + 1e-6, (s.start, s.grid_kwh)


def test_the_dear_evening_is_kept_in_practice():
    """Run as it really runs: plan, do the first quarter, plan again with the real level."""
    hours, soc, evening_bought = _hours(), 93.0, 0.0
    for i in range(len(hours)):
        p = plan_battery(hours[i:], soc, B, end_value=1.6)
        soc, grid = carried_out(p, hours[i:], soc, B)[0]
        if 17 <= hours[i].start.hour < 21:
            evening_bought += max(0.0, grid)
    assert evening_bought < 0.2  # the battery covers 17-21 (it bought about 1 kWh at 3.1-3.2 kr before)
