"""#162: a charger refusing its current limit (Zaptec, not the installation's owner) is started and stopped anyway."""
import asyncio

from energy_pilot import control as C


class HA:
    def __init__(self):
        self.states, self.sent = {}, []

    async def call_service(self, domain, service, data):
        if domain == "number":
            raise RuntimeError("Set current limit to 16.0 failed")
        self.sent.append(data["entity_id"])


def _ctl():
    c = C.Controller.__new__(C.Controller)
    c.ha = HA()
    c.entities = {"car": ["number.zap_available_current", "button.zap_resume_charging", "switch.zap_charging"]}
    settings = {}
    c.ov = type("O", (), {"settings": settings, "save": lambda self, ch: settings.update(ch)})()
    c._fresh_bits = lambda calls: _same(calls)
    c._leaves = lambda part: False
    c._split = lambda call: []
    c._registers_off = lambda calls: _same([])
    return c


async def _same(x):
    return x


CALLS = [{"domain": "number", "service": "set_value", "data": {"entity_id": "number.zap_available_current", "value": 16}},
         {"domain": "button", "service": "press", "data": {"entity_id": "button.zap_resume_charging"}}]


def test_refused_current_still_starts(monkeypatch):
    async def fast(_):
        return None
    monkeypatch.setattr(C.asyncio, "sleep", fast)
    c = _ctl()
    asyncio.run(c._send([dict(x) for x in CALLS], force=True))
    assert "button.zap_resume_charging" in c.ha.sent
    c.ha.sent.clear()
    asyncio.run(c._send([dict(x) for x in CALLS], force=True))  # not tried again for 15 minutes
    assert c.ha.sent == ["button.zap_resume_charging"]
    c._cur_wait["number.zap_available_current"] = 0  # 15 minutes later: tried again
    c.ha.sent.clear()
    asyncio.run(c._send([dict(x) for x in CALLS], force=True))
    assert c.ha.sent == ["button.zap_resume_charging"]  # (refused again here)


class OkHA(HA):
    async def call_service(self, domain, service, data):
        self.sent.append(data["entity_id"])


def test_zaptec_current_at_most_every_5_minutes(monkeypatch):
    async def fast(_):
        return None
    monkeypatch.setattr(C.asyncio, "sleep", fast)
    c = _ctl()
    c.ha, c.platforms = OkHA(), {"car": "zaptec"}
    asyncio.run(c._send([dict(x) for x in CALLS], force=True))
    assert c.ha.sent == ["number.zap_available_current", "button.zap_resume_charging"]
    c.ha.sent.clear()
    asyncio.run(c._send([dict(x) for x in CALLS], force=True))
    assert c.ha.sent == ["button.zap_resume_charging"]


def test_a_lone_current_waits_too(monkeypatch):
    async def fast(_):
        return None
    monkeypatch.setattr(C.asyncio, "sleep", fast)
    c = _ctl()
    c.ha, c.platforms = OkHA(), {"car": "zaptec"}
    asyncio.run(c._send([dict(CALLS[0])], force=True))
    c.ha.sent.clear()
    assert asyncio.run(c._send([dict(CALLS[0])], force=True)) == "ok" and c.ha.sent == []


def test_zaptec_low_step_skipped():
    from energy_pilot import adapters
    assert adapters.CHARGER_SERVICES["zaptec"]["current_every_s"] == 900
