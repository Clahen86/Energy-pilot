"""#376: the SolPlanet slot moved every half hour; written again before its clear had taken, it overlapped the old one,
was refused, and the battery discharged in Custom mode. Now fixed 2-hour blocks: the same slot within a block, blocks
touch and never overlap."""
from datetime import datetime

from energy_pilot import adapters


def test_fixed_two_hour_blocks():
    a = adapters.alpha_windows(datetime(2026, 12, 27, 2, 5))
    b = adapters.alpha_windows(datetime(2026, 12, 27, 2, 35))
    c = adapters.alpha_windows(datetime(2026, 12, 27, 4, 0))
    assert (a["sp_h"], a["sp_m"], a["sp_dur"]) == (b["sp_h"], b["sp_m"], b["sp_dur"]) == (2, 0, 2)
    assert (c["sp_h"], c["sp_dur"]) == (4, 2)
    late = adapters.alpha_windows(datetime(2026, 12, 27, 23, 45))
    assert late["sp_h"] + late["sp_dur"] <= 24
