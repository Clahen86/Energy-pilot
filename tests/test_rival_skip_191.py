"""#191: a day left out of "Your plan vs Energy Pilot" is shown but not counted; the starting round trip is realistic."""
from energy_pilot import rival
from energy_pilot.batterytype import TYPES


def _r(tmp_path):
    r = rival.Rival(tmp_path)
    r.state["days"] = {"2026-12-12": {"own": 7.19, "ep": -2.81, "diff": 10.0}, "2026-12-13": {"own": 7.66, "ep": 7.65, "diff": 0.01},
                       "2026-12-14": {"own": 7.16, "ep": 6.67, "diff": 0.49}}
    return r


def test_a_skipped_day_is_shown_but_not_counted(tmp_path):
    s = _r(tmp_path).summary(None, ["2026-12-12"])
    assert s["days"] == 2 and s["diff"] == 0.5
    assert [r.get("skip", False) for r in s["last"]] == [True, False, False]


def test_nothing_skipped_is_as_before(tmp_path):
    assert _r(tmp_path).summary(None)["diff"] == 10.5


def test_starting_round_trip_is_from_the_socket_and_back():
    assert TYPES["lfp"]["eff"] <= 0.9 and TYPES["nmc"]["eff"] < TYPES["lfp"]["eff"]
