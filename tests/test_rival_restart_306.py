"""#306: after a price setting changed, the comparison started again from the next day and its table vanished - the
owner thought it was gone. Now it says when it starts again."""

from energy_pilot.rival import Rival


def test_restart_is_said():
    r = Rival.__new__(Rival)
    r.state = {"days": {"2026-12-20": {"own": 5.0, "ep": 4.5, "diff": 0.5}}}
    x = r.summary("2026-12-24")
    assert x == {"restart": "2026-12-24", "earlier": 1, "last": []}
    assert r.summary(None)["days"] == 1
    r.state = {"days": {}}
    assert r.summary("2026-12-24") is None
