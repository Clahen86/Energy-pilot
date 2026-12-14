"""#216: the bigger answers are sent compressed when the browser takes it."""
import asyncio

from aiohttp import web
from aiohttp.test_utils import make_mocked_request

from energy_pilot.web import _gzip


def _run(body, enc):
    async def h(_r):
        return web.json_response(body)
    req = make_mocked_request("GET", "/api/overview", headers={"Accept-Encoding": enc} if enc else {})
    return asyncio.run(_gzip(req, h))


def test_big_answers_compressed_small_ones_not():
    big = {"x": "a" * 10000}
    assert _run(big, "gzip, deflate")._compression
    assert not _run(big, "")._compression
    assert not _run({"ok": True}, "gzip")._compression


def test_timings_are_measured():
    from energy_pilot import timing

    with timing.measure("x"):
        pass
    v = timing.view()["x"]
    assert v["n"] == 1 and v["max_ms"] >= 0
