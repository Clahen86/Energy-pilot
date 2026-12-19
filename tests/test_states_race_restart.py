"""A change made just as Energy Pilot connects (the stopping app put the battery back to normal) isn't lost: it listens
before it reads the states, and the newer state stays - else the control looked as it was and was never written again."""

import asyncio
import json

import aiohttp

from energy_pilot import ha as ha_mod

E = "select.growatt_sph_battery_first_grid_charge"


def st(state, t):
    return {"entity_id": E, "state": state, "attributes": {}, "last_updated": t}


class WS:
    def __init__(self, order):
        self.q, self.order, self.closed = asyncio.Queue(), order, False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def receive_json(self):
        return {"type": "auth_ok"}

    async def send_json(self, msg):
        if msg.get("type") == "auth":
            return
        self.order.append(msg["type"])
        result = None
        if msg["type"] == "get_config":
            result = {"version": "x"}
        elif msg["type"] == "get_states":
            # the snapshot was taken before the change; the change's event comes before the answer
            if "subscribe_events" in self.order:
                self.q.put_nowait(json.dumps({"type": "event", "event": {"event_type": "state_changed", "data": {
                    "entity_id": E, "old_state": st("Enabled", "2026-12-19T02:37:23+00:00"),
                    "new_state": st("Disabled", "2026-12-19T02:37:24.09+00:00")}}}))
            result = [st("Enabled", "2026-12-19T02:37:23+00:00")]
        self.q.put_nowait(json.dumps({"id": msg["id"], "type": "result", "success": True, "result": result}))

    def __aiter__(self):
        return self

    async def __anext__(self):
        m = await self.q.get()
        if m is None:
            raise StopAsyncIteration
        return type("M", (), {"type": aiohttp.WSMsgType.TEXT, "json": lambda self, m=m: json.loads(m)})()


def test_change_while_connecting_is_kept(monkeypatch):
    monkeypatch.setattr(ha_mod, "endpoints", lambda: ("ws://x", "http://x", "t"))
    h = ha_mod.HomeAssistant()
    order = []
    ws = WS(order)
    h.session = type("S", (), {"ws_connect": lambda self, *a, **k: ws})()

    async def go():
        task = asyncio.create_task(h._connect())
        await asyncio.wait_for(h.connected.wait(), 5)
        ws.q.put_nowait(None)
        await asyncio.wait_for(task, 5)

    asyncio.run(go())
    assert order.index("subscribe_events") < order.index("get_states")
    assert h.states[E]["state"] == "Disabled"
