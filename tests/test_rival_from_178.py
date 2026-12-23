"""#178: "Your plan vs Energy Pilot" counted the setup days (a wrong sell price, an extra battery) - from a change to the
battery, prices or selling it counts again from the next whole day; the days stay kept."""
from energy_pilot.rival import Rival


def test_counts_from_the_day_given(tmp_path):
    r = Rival(tmp_path)
    r.state["days"] = {"2026-12-10": {"own": 5.0, "ep": -5.0, "diff": 10.0}, "2026-12-12": {"own": 3.0, "ep": 3.0, "diff": 0.0}}
    assert r.summary()["diff"] == 10.0
    s = r.summary("2026-12-11")
    assert s["days"] == 1 and s["diff"] == 0.0
    assert r.summary("2026-12-13") == {"restart": "2026-12-13", "earlier": 2, "last": []} and len(r.state["days"]) == 2  # said, not gone (#306)
