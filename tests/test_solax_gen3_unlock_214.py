"""#214: a locked SolaX Gen3 ignored every setting - the profile unlocks it first in each step."""
from energy_pilot.adapters import PROFILES


def test_unlocked_first_in_every_step():
    p = PROFILES["solax_modbus_gen3"]
    for step in ("normal", "hold", "charge", "export"):
        assert p[step][0] == (r"select\..*lock_state$", "select", "Unlocked - Advanced")
    assert r"select\..*lock_state$" in p["optional"]
