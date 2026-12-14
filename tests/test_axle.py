"""Axle Energy grid events (UK): found through HA's Axle integration, planned for (paid export), and the battery let go
of while Axle runs it - taken again at once when the event ends, or done by Energy Pilot when Axle doesn't move it."""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from energy_pilot import axle
from energy_pilot import control as C

NOW = datetime(2026, 12, 2, 17, 0, tzinfo=timezone.utc)


def _states(start, end, kind="export", part="Opted in"):
    return {"sensor.axle_energy_event_start": {"state": start.isoformat()},
            "sensor.axle_energy_event_end": {"state": end.isoformat()},
            "sensor.axle_energy_event_type": {"state": kind},
            "sensor.axle_energy_participation": {"state": part}}


@dataclass
class H:
    start: datetime
    length: float
    price: float
    sell: float


def test_no_axle_no_event():
    assert axle.event({}) is None
    s = _states(NOW, NOW + timedelta(hours=1))
    s["sensor.axle_energy_event_start"]["state"] = "unknown"
    assert axle.event(s) is None


def test_opted_out_is_no_event():
    assert axle.event(_states(NOW, NOW + timedelta(hours=1), part="Opted out")) is None


def test_export_event_pays_on_top_in_its_slots():
    hours = [H(NOW + timedelta(minutes=30 * i), 0.5, 0.25, 0.15) for i in range(4)]
    ev = axle.apply(hours, NOW, _states(NOW + timedelta(minutes=30), NOW + timedelta(minutes=90)))
    assert ev and ev["kind"] == "export"
    assert [round(h.sell, 2) for h in hours] == [0.15, 1.15, 1.15, 0.15]


def test_import_event_is_free():
    hours = [H(NOW, 1.0, 0.3, 0.1), H(NOW + timedelta(hours=1), 1.0, 0.3, 0.1)]
    axle.apply(hours, NOW, _states(NOW, NOW + timedelta(minutes=30), kind="import"))
    assert hours[0].price == 0.15 and hours[1].price == 0.3


def test_hands_off_while_axle_drives_then_back():
    s = _states(NOW, NOW + timedelta(hours=1))
    w = axle.Watch()
    assert not w.hands_off(s, NOW - timedelta(minutes=1), {"battery": 0})
    assert w.hands_off(s, NOW + timedelta(minutes=2), {"battery": 0})  # Axle has time to start
    assert w.hands_off(s, NOW + timedelta(minutes=20), {"battery": -3000, "grid": -2000})  # Axle exports
    assert w.hands_off(s, NOW + timedelta(minutes=40), {"battery": 0, "grid": 500})  # a pause later: still Axle's
    assert not w.hands_off(s, NOW + timedelta(hours=1), {"battery": 0})


def test_axle_not_driving_energy_pilot_does_it():
    s = _states(NOW, NOW + timedelta(hours=1))
    w = axle.Watch()
    assert not w.hands_off(s, NOW + timedelta(minutes=11), {"battery": 200})
    assert not w.hands_off(s, NOW + timedelta(minutes=12), {"battery": -3000})  # stays taken till the end


class Ov:
    def __init__(self, states):
        self.settings = {"control": {"battery": "control"}}
        self.states = states

    def role(self, _):
        return None

    def flow(self):
        return {"battery": 0, "soc": 50}


def test_controller_blocks_and_retakes(monkeypatch):
    s = _states(datetime.now(timezone.utc) - timedelta(minutes=1), datetime.now(timezone.utc) + timedelta(hours=1))
    ctl = C.Controller.__new__(C.Controller)
    ctl.ha = type("HA", (), {"states": s})()
    ctl.ov = Ov(s)
    ctl.last = {"battery": {"t": 0, "intent": "charge"}}
    monkeypatch.setattr(ctl, "bat_parts", lambda: [])
    monkeypatch.setattr(ctl, "profile_steps", lambda p: {"x": []})
    monkeypatch.setattr(ctl, "check", lambda p: {})
    ctl._axle()
    assert ctl.axle_hold("battery") and ctl.blocked("battery") is None  # letting go still works in an event
    s["sensor.axle_energy_event_end"]["state"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    ctl._axle()
    assert not ctl.axle_hold("battery") and "battery" not in ctl.last  # everything written again at once


def test_notes_have_texts():
    from energy_pilot import overview
    src = open(overview.__file__).read()
    assert src.count('"axle":') == 9 and src.count('"axle_import":') == 9  # one per language (Polish too)


def test_self_use_discharge_is_not_axle_exporting():
    s = _states(NOW, NOW + timedelta(hours=1))
    w = axle.Watch()
    # the battery covers the house, nothing goes out: not Axle - Energy Pilot does the event after 10 minutes
    assert w.hands_off(s, NOW + timedelta(minutes=2), {"battery": -1500, "grid": 0})
    assert not w.hands_off(s, NOW + timedelta(minutes=11), {"battery": -1500, "grid": 0})
