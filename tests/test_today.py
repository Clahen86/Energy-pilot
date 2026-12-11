"""The front page's "Today": runs of what Energy Pilot told the battery, merged over short breaks, with whether the
battery followed; and the plan's next change."""
from datetime import datetime
from zoneinfo import ZoneInfo

from energy_pilot import timeline as T

TZ = ZoneInfo("Europe/Copenhagen")


def _rows(spec):
    t0 = datetime(2026, 12, 1, 2, 0, tzinfo=TZ).timestamp()
    out = []
    for i, (want, bat) in enumerate(spec):
        out.append({"t": int(t0 + 300 * i), "do": {"battery": ["control", want]}, "battery": bat, "soc": 30 + i, "price": 1.5})
    return out


def test_runs_merge_over_a_short_break_and_say_if_followed():
    rows = _rows([("charge", 3000)] * 6 + [("normal", 0)] * 2 + [("charge", 3000)] * 6 + [("export", 500)] * 4)
    got = T.today(rows, TZ, datetime(2026, 12, 1, 9, tzinfo=TZ))
    assert [(r["do"], r["from"], r["ok"]) for r in got] == [("charge", "02:00", True), ("export", "03:10", False)]


def test_shadow_runs_have_no_check_and_normal_is_not_listed():
    rows = [{**r, "do": {"battery": ["shadow", r["do"]["battery"][1]]}} for r in _rows([("hold", 0)] * 6 + [("normal", 0)] * 6)]
    got = T.today(rows, TZ, datetime(2026, 12, 1, 9, tzinfo=TZ))
    assert len(got) == 1 and got[0]["ok"] is None and got[0]["mode"] == "shadow"


def test_next_change_of_the_plan():
    steps = [{"t": f"2026-12-01T0{h}:00:00+01:00", "action": a} for h, a in ((1, "discharge"), (2, "charge_grid"), (3, "charge_grid"), (4, "hold"))]
    n = T.next_step({"battery": {"steps": steps, "slot_min": 60}})
    assert n["do"] == "charge" and n["t"].startswith("2026-12-01T02") and n["until"].startswith("2026-12-01T03:00:00+00")


def test_run_says_sent_confirmed_measured_and_recovered():
    rows = _rows([("charge", 3000)] * 6)
    for i, r in enumerate(rows):
        r["sent"] = ["fail", 0, 0] if i < 2 else ["ok", 2, 0]
    got = T.today(rows, TZ, datetime(2026, 12, 1, 9, tzinfo=TZ))[0]
    assert got["sent"] == "ok" and got["fixed"] is True and got["seen"] is True and got["kw"] == 3.0


def test_run_without_send_info_has_none_and_snapshot_keeps_the_last_order():
    got = T.today(_rows([("hold", 0)] * 6), TZ, datetime(2026, 12, 1, 9, tzinfo=TZ))[0]
    assert "sent" not in got

    class Ctl:
        last = {"battery": {"result": "not_confirmed", "confirm": None, "intent": "charge"}}

        def intents(self):
            return {"battery": {"intent": "charge"}}

        def mode(self, p):
            return "control"

    class Ov:
        def flow(self):
            return {"battery": 100.0}

    row = T.snapshot(Ov(), None, Ctl())
    assert row["sent"] == ["nc", 0, 0] and row["do"]["battery"] == ["control", "charge"]
