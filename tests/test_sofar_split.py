"""Sofar ME 3000-SP (#79): the inverter refused the timed block in one write. Then it is written register by register
(the mode last), and that way is kept for this inverter. A self-test step whose register write was refused fails -
never "ok" because the battery happened to rest already."""

import asyncio

from energy_pilot import control as C
from energy_pilot import selftest as S


def _block(values, dev="d1"):
    return {"domain": "solarman", "service": "write_multiple_registers", "data": {"device": dev, "address": 0x1200, "values": values}}


class Ov:
    def __init__(self):
        self.settings = {}

    def save(self, d):
        self.settings.update(d)


class RegHA:
    """Refuses any write of more than one register; takes single ones."""

    def __init__(self, single_ok=True):
        self.states, self.writes, self.single_ok = {}, [], single_ok

    async def call_service(self, domain, service, data):
        if len(data["values"]) > 1:
            raise RuntimeError("Validation error: The value contained in the request data field is not an allowable value")
        if not self.single_ok:
            raise RuntimeError("Validation error: not an allowable value")
        self.writes.append((data["address"], data["values"][0]))


def _ctl(ha):
    ctl = C.Controller.__new__(C.Controller)
    ctl.ha, ctl.ov, ctl.services, ctl.regs = ha, Ov(), set(), {"sofar_me": {"device": "d1", "block": (0x1200, 7), "controls": {}}}
    ctl.ov.settings["inverter_profile"] = "sofar_me"
    return ctl


def _fast(monkeypatch):
    async def fast(_):
        return None
    monkeypatch.setattr(C.asyncio, "sleep", fast)


def test_split_puts_the_mode_last():
    out = C.Controller._split(_block([2, 1, 2, 3, 4, 5, 6]))
    assert [(c["data"]["address"], c["data"]["values"]) for c in out] == \
        [(0x1200, [0]), (0x1201, [1]), (0x1202, [2]), (0x1203, [3]), (0x1204, [4]), (0x1205, [5]), (0x1206, [6]), (0x1200, [2])]
    assert C.Controller._split(_block([0, 1]))[0]["data"]["values"] == [1]  # already Auto: no extra write
    assert C.Controller._split(_block([2])) == []
    assert C.Controller._split({"domain": "select", "service": "select_option", "data": {"entity_id": "x"}}) == []


def test_a_refused_block_is_written_one_by_one_and_remembered(monkeypatch):
    _fast(monkeypatch)
    ha = RegHA()
    ctl = _ctl(ha)
    assert asyncio.run(ctl._send([_block([2, 5888, 5889, 5918, 5919, 0, 0])], force=True)) == "ok"
    assert ha.writes[0] == (0x1200, 0) and ha.writes[-1] == (0x1200, 2) and len(ha.writes) == 8
    assert "d1" in ctl.ov.settings["reg_single"] and ctl.last_split is True
    # read back as meant: the passing Auto isn't written again over Timed
    assert ha.writes.count((0x1200, 0)) == 1
    # the next time straight to single writes - the refused block isn't sent again
    ha.writes.clear()
    blocks = []
    orig = ha.call_service

    async def spy(domain, service, data):
        if len(data["values"]) > 1:
            blocks.append(data)
        await orig(domain, service, data)
    ha.call_service = spy
    assert asyncio.run(ctl._send([_block([2, 5888, 5889, 5918, 5919, 1000, 0])], force=True)) == "ok"
    assert blocks == [] and ha.writes[0] == (0x1200, 0) and ha.writes[-1] == (0x1200, 2)


def test_refused_both_ways_fails(monkeypatch):
    _fast(monkeypatch)
    ctl = _ctl(RegHA(single_ok=False))
    res = asyncio.run(ctl._send([_block([2, 0, 0, 0, 0, 0, 0])], force=True))
    assert res.startswith("failed: solarman.") and "reg_single" not in ctl.ov.settings and not ctl.last_split
    assert "allowable" in ctl.last_send_error


def test_a_half_written_split_ends_in_auto(monkeypatch):
    _fast(monkeypatch)

    class Half(RegHA):
        async def call_service(self, domain, service, data):
            if len(data["values"]) == 1 and data["address"] == 0x1203:
                raise RuntimeError("not an allowable value")
            await super().call_service(domain, service, data)
    ha = Half()
    res = asyncio.run(_ctl(ha)._send([_block([2, 1, 2, 3, 4, 5, 6])], force=True))
    assert res.startswith("failed") and ha.writes[-1] == (0x1200, 0) and (0x1200, 2) not in ha.writes


def test_the_way_is_kept_on_disk():
    from energy_pilot import overview
    assert '"reg_single"' in open(overview.__file__).read()


class TestCtl:
    """The controller as the self-test sees it: every write refused."""

    def __init__(self):
        self.ha = type("HA", (), {"states": {}})()
        self.last_send_error = "solarman.write_multiple_registers: not an allowable value"
        self.last_split = False

    async def _send(self, calls, force=False):
        return "failed: solarman.write_multiple_registers"

    def _matches(self, c):
        return None

    def profile_key(self, _part):
        return "sofar_me"


class FlowOv(Ov):
    def flow(self):
        return {"battery": 0, "grid": 300}  # resting already: "hold" would look right


def test_a_refused_register_write_fails_the_step_at_once(monkeypatch):
    async def never(*_a, **_k):
        raise AssertionError("the battery must not be watched after a refused write")
    t = S.SelfTest(TestCtl(), FlowOv())
    monkeypatch.setattr(t, "_watch", never)
    asyncio.run(t._step("battery", "hold", [_block([2, 0, 0, 0, 0, 0, 0])], lambda f, b: True, 60, {}))
    r = t.state["results"][-1]
    assert r["result"] == "failed" and r["why"] == "rejected"


def test_the_test_puts_the_registers_back():
    saved = {"select.x": "a", "reg:address:d1:4609": "100", "reg:address:d1:4608": "3", "reg:address:d1:4613": "500"}
    calls = S.SelfTest._restore_calls(saved)
    regs = [(c["data"]["address"], c["data"]["values"][0]) for c in calls if c["domain"] == "solarman"]
    assert regs == [(4609, 100), (4613, 500), (4608, 3)]  # not one run: one by one, the mode last
    assert any(c["domain"] == "select" for c in calls)
    run = {f"reg:address:d1:{a}": str(a - 4600) for a in range(4608, 4615)}
    calls = S.SelfTest._restore_calls(run)
    assert calls == [{"domain": "solarman", "service": "write_multiple_registers",
                      "data": {"device": "d1", "address": 4608, "values": [8, 9, 10, 11, 12, 13, 14]}}]


def test_register_snapshot_before_the_test():
    class Ctl:
        def regs_for(self, _p):
            from energy_pilot import registers
            return {"device": "d1", "field": "address", "controls": registers.MAPS["sofar_me"][0]["controls"]}

        def _pool(self, _p):
            return []

        async def _read_now(self, dev, addrs):
            return {a: 7 for a in addrs}
    t = S.SelfTest(Ctl(), Ov())
    snap = asyncio.run(t._reg_snapshot(["battery"]))
    assert snap["reg:address:d1:4608"] == "7" and len(snap) == 7
    assert asyncio.run(t._reg_snapshot(["car"])) == {}


def test_registers_not_read_stop_the_test():
    import pytest

    class Ctl:
        def regs_for(self, _p):
            from energy_pilot import registers
            return {"device": "d1", "field": "address", "controls": registers.MAPS["sofar_me"][0]["controls"]}

        def _pool(self, _p):
            return []

        async def _read_now(self, dev, addrs):
            return {addrs[0]: 2}  # only one of seven
    with pytest.raises(RuntimeError):
        asyncio.run(S.SelfTest(Ctl(), Ov())._reg_snapshot(["battery"]))
