"""#158: Luxpower reads its settings back slowly - the self-test waits 5 minutes a step, not 2."""
from energy_pilot import selftest


def test_luxpower_is_slow():
    assert "luxpower" in selftest.SLOW and selftest.WAIT_S["slow"] == 300
