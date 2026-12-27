"""energy_pilot.planned_run (#228): a run Home Assistant starts by itself - shown, counted in the plan, never started."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from energy_pilot import plannedrun
from energy_pilot.overview import Overview

TZ = ZoneInfo("Europe/Copenhagen")
NOW = datetime(2026, 12, 28, 22, 0, tzinfo=TZ)


def test_endpoint_adds_and_defaults_kwh():
    st, out, runs = plannedrun.answer({"name": "Opvaskemaskine", "start": "2026-12-29T02:00:00", "minutes": 120}, None, NOW)
    assert st == 200 and len(runs) == 1 and runs[0]["kwh"] == 2.0  # ~1 kW without a learned run
    assert out["runs"][0]["end"].startswith("2026-12-29T04:00") and not out["runs"][0]["running"]


def test_learned_thing_of_the_same_name_gives_the_kwh():
    things = [{"id": "dw", "name": "opvaskemaskine", "kind": "machine"}]
    _, _, runs = plannedrun.answer({"name": "Opvaskemaskine", "start": "2026-12-29T02:00:00", "minutes": 90}, None, NOW,
                                   things, lambda t: (0.85, 90, 0.57))
    assert runs[0]["kwh"] == 0.85


def test_bad_requests():
    assert plannedrun.answer({"start": "2026-12-29T02:00", "minutes": 60}, None, NOW)[0] == 400  # no name
    assert plannedrun.answer({"name": "x", "start": "2026-12-29T02:00", "minutes": 2}, None, NOW)[0] == 400
    assert plannedrun.answer({"name": "x", "start": "2026-12-29T02:00", "minutes": 721}, None, NOW)[0] == 400
    assert plannedrun.answer({"name": "x", "start": "2026-12-28T10:00", "minutes": 60}, None, NOW)[0] == 400  # over
    assert plannedrun.answer({"name": "x", "start": "nope", "minutes": 60}, None, NOW)[0] == 400
    assert plannedrun.answer({"name": "x", "start": "2026-12-29T02:00", "minutes": 60, "kwh": 0}, None, NOW)[0] == 400


def test_same_name_replaces_and_cancel_removes():
    _, _, runs = plannedrun.answer({"name": "Vask", "start": "2026-12-29T01:00:00", "minutes": 60, "kwh": 1}, None, NOW)
    _, _, runs = plannedrun.answer({"name": "Tørretumbler", "start": "2026-12-29T03:00:00", "minutes": 60}, runs, NOW)
    _, _, runs = plannedrun.answer({"name": "vask ", "start": "2026-12-29T05:00:00", "minutes": 90, "kwh": 1.5}, runs, NOW)
    assert [r["name"] for r in runs] == ["Tørretumbler", "vask"] and runs[1]["kwh"] == 1.5
    st, _, runs = plannedrun.answer({"name": "VASK", "cancel": True}, runs, NOW)
    assert st == 200 and [r["name"] for r in runs] == ["Tørretumbler"]


def test_gone_after_its_end():
    runs = plannedrun.put(None, "Vask", NOW + timedelta(hours=1), 60, 1.0, NOW)
    assert plannedrun.live(runs, NOW + timedelta(minutes=119))
    assert plannedrun.live(runs, NOW + timedelta(hours=2)) == []
    assert plannedrun.view(runs, NOW + timedelta(minutes=70))[0]["running"]


def test_counted_in_the_slots_it_covers():
    runs = plannedrun.put(None, "Opvask", NOW + timedelta(minutes=30), 90, 1.5, NOW)  # 22:30-00:00, 1 kW
    slots = [(NOW + timedelta(hours=i), 1.0) for i in range(4)]
    got = plannedrun.per_slot(runs, slots, NOW)
    assert round(got[NOW], 3) == 0.5 and round(got[NOW + timedelta(hours=1)], 3) == 1.0 and NOW + timedelta(hours=2) not in got
    # already half way: only what is left
    later = plannedrun.per_slot(runs, slots, NOW + timedelta(minutes=45))
    assert round(later[NOW], 3) == 0.25


def test_engine_adds_it_to_the_house_load():
    import inspect

    from energy_pilot import engine
    assert "plannedrun" in inspect.getsource(engine) and "per_slot" in inspect.getsource(engine)


def test_kept_in_the_settings(tmp_path):
    o = Overview(SimpleNamespace(states={}, config={}), tmp_path)
    o.save({"planned_runs": [{"name": "Vask", "start": NOW.isoformat(), "minutes": 60, "kwh": 1}]})
    again = Overview(SimpleNamespace(states={}, config={}), tmp_path)
    assert again.settings["planned_runs"][0]["name"] == "Vask"
