"""Privacy before HACS (1.57.0): nothing to the developer before the user answers (a new installation), an older one
goes on until it answers, an answer is respected; rooms and floors masked and no states sent; answers to a report with
sharing off only while it is open; Strømligning gets a rounded place."""
import asyncio
import time
from types import SimpleNamespace

from energy_pilot import setupinfo, stromligning
from energy_pilot import telemetry as T


def ov(settings=None):
    store = dict(settings or {})
    return SimpleNamespace(settings=store, save=lambda d: store.update(d),
                           ha=SimpleNamespace(states={}, config={"country": "DK"})), store


def test_a_new_installation_sends_nothing_until_it_answers():
    o, store = ov()
    t = T.Telemetry(o, "https://x.example")
    assert store["share_new"] is True and not t.on and t.asking
    sent = []
    t._post = lambda kind, payload: sent.append(kind)
    t.event("test", {})
    assert sent == [] and t.answer_every() is None and not t.hours_on
    store.update(share_anonymous=True, share_asked="2026-12-28T10:00:00Z")
    assert t.on and not t.asking


def test_an_older_installation_goes_on_until_it_answers_and_an_answer_is_respected():
    o, store = ov({"install_id": "a" * 32, "first_seen": "2026-10-01"})
    t = T.Telemetry(o, "https://x.example")
    assert "share_new" not in store and t.on and t.asking  # as before 1.57.0, and asked once
    store["share_anonymous"] = False
    assert not t.on and not t.asking
    o2, _ = ov({"install_id": "b" * 32, "share_anonymous": True})
    assert T.Telemetry(o2, "https://x.example").on and not T.Telemetry(o2, "https://x.example").asking


def test_replies_with_sharing_off_only_while_a_sent_report_is_open():
    now = time.time()
    o, store = ov({"install_id": "c" * 32, "share_anonymous": False, "last_error": now})
    t = T.Telemetry(o, "https://x.example")
    assert not t.wants_answers()  # an error alone: never with sharing off
    store["last_report"] = {"t": now - 3600}
    assert t.wants_answers()  # just sent, not listed yet
    store["replies"] = {"reports": [{"id": "1", "state": "open", "msgs": []}]}
    assert t.wants_answers()
    store["replies"] = {"reports": [{"id": "1", "state": "closed", "closed_at": "2026-12-28T10:00:00Z", "msgs": []}]}
    assert not t.wants_answers()  # closed
    store.update(last_report={"t": now - 15 * 86400}, replies={"reports": [{"id": "1", "state": "open", "msgs": []}]})
    assert not t.wants_answers()  # over 14 days since the last word
    recent = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 86400))
    store["replies"] = {"reports": [{"id": "1", "state": "open", "msgs": [{"from": "dev", "t": recent}]}]}
    assert t.wants_answers()  # an answer yesterday keeps it going


def test_setup_ids_lose_rooms_and_floors_and_states_stay_home():
    ov2 = SimpleNamespace(ha=SimpleNamespace(states={}, config={}))
    words = setupinfo.personal_words(ov2, {}, ["Kælder"], ["Første sal"])
    assert dict(words) == {"kaelder": "<area>", "forste_sal": "<floor>"}
    assert setupinfo.mask("switch.kaelder_inverter_charge", {}, {}, words) == "switch.<area>_inverter_charge"
    states = {"select.inv_mode": {"state": "Selling First", "attributes": {"options": ["Selling First", "Zero Export"]}}}
    row = setupinfo.entity("select.inv_mode", "export", states, {}, {}, False, [])
    assert "state" not in row and row["options"] == ["Selling First", "Zero Export"]
    assert setupinfo.entity("select.inv_mode", "export", states, {}, {}, True, [])["state"] == "Selling First"  # "Share my setup" only


def test_stromligning_gets_a_rounded_place():
    asked = {}

    async def fake(session, path, params):
        asked.update(params)
        return [{"id": "radius_c"}]

    stromligning._get, keep = fake, stromligning._get
    try:
        assert asyncio.run(stromligning.grid_company(None, 55.676098, 12.568337)) == "radius_c"
    finally:
        stromligning._get = keep
    assert asked == {"lat": 55.68, "long": 12.57}
