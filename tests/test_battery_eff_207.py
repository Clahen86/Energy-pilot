"""#207: the owner's own round-trip efficiency wins over the learned one, and the learned one can be measured again."""
from energy_pilot.engine import Engine


class _S(dict):
    pass


def _eng(own=None):
    e = Engine.__new__(Engine)

    class Ov:
        settings = {"battery_eff_pct": own} if own is not None else {}

        def role(self, _r):
            return None
    e.ov = Ov()

    class BL:
        s = {"in_pp": [1, 2, 3], "out_pp": [1, 2, 3]}

        def efficiency(self, ds):
            return 0.93
    e.batt_learn = BL()
    e._shared_eff = lambda kind: None
    return e


def test_own_value_wins():
    assert _eng(78)._efficiency("lfp") == 0.78
    assert _eng(78)._efficiency("lfp", own_ok=False) == 0.93
    assert _eng()._efficiency("lfp") == 0.93


def test_out_of_range_own_value_is_ignored():
    assert _eng(30)._efficiency("lfp") == 0.93


def test_measure_again_forgets_the_learned_points():
    from energy_pilot.acsteps import AcSteps
    from energy_pilot.blend import BatteryLearner
    from energy_pilot.cycles import CycleMeter

    e = Engine.__new__(Engine)
    state = {"battery_learned": {"in_pp": [1.0] * 5, "out_pp": [0.9] * 5}, "cycles": {"in": {"a": 1}, "out": {"b": 1}, "last": 1},
             "ac_steps": {"in": [1], "out": [2]}}

    class L:
        pass
    e.learning = L()
    e.learning.state = state
    e.learning.save = lambda: None
    e.batt_learn, e.ac_steps, e.cycles = BatteryLearner(state), AcSteps(state), CycleMeter(state, lambda: None)
    e.relearn_efficiency()
    assert state["battery_learned"]["in_pp"] == [] and state["battery_learned"]["out_pp"] == []
    assert state["cycles"]["in"] == {} and state["ac_steps"] == {"in": [], "out": []}
    assert e.cycles.s is state["cycles"] and e.ac_steps.s is state["ac_steps"]
