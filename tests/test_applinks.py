"""Phone links (#111): only links Energy Pilot made get in; view-only links can't change anything; no link manages links."""
import asyncio
from types import SimpleNamespace

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from energy_pilot import applinks
from energy_pilot.web import guard


def _app(settings):
    ov = SimpleNamespace(settings=settings, save=lambda d: settings.update(d))
    app = web.Application(middlewares=[guard(None, addon=False, overview=ov)])

    async def ok(req):
        return web.json_response({"link": req.get("link", {}).get("name")})

    app.router.add_get("/api/overview", ok)
    app.router.add_post("/api/settings", ok)
    app.router.add_get("/api/app_links", ok)
    return app, ov


def _run(settings, fn):
    async def go():
        app, ov = _app(settings)
        async with TestClient(TestServer(app)) as c:
            return await fn(c, ov)
    return asyncio.run(go())


def test_rules():
    look, both = applinks.make("Phone", False), applinks.make("Tablet", True)
    s = {"app_links": [look, both]}

    async def fn(c, ov):
        h = lambda x: {applinks.HEADER: x["token"]}
        assert (await c.get("/api/overview", headers=h(look))).status == 200
        assert (await c.post("/api/settings", json={}, headers=h(look))).status == 403  # view only
        assert (await c.post("/api/settings", json={}, headers=h(both))).status == 200
        assert (await c.get("/api/app_links", headers=h(both))).status == 403  # a link never manages links
        assert (await c.get("/api/overview", headers={applinks.HEADER: "x" * 32})).status == 403  # unknown
        assert (await c.get("/api/overview", headers={applinks.HEADER: ""})).status == 403
        assert (await c.get("/api/app_links")).status == 200  # Home Assistant's own page
        await c.get("/api/overview", headers={"X-EP-Outside": "https://abc.ui.nabu.casa"})
        assert ov.outside == "https://abc.ui.nabu.casa"
    _run(s, fn)
    assert look["used"]  # last used noted


def test_deleted_link_stops_working_others_keep():
    a, b = applinks.make("A", False), applinks.make("B", False)
    s = {"app_links": [a, b]}

    async def fn(c, ov):
        s["app_links"] = [b]
        assert (await c.get("/api/overview", headers={applinks.HEADER: a["token"]})).status == 403
        assert (await c.get("/api/overview", headers={applinks.HEADER: b["token"]})).status == 200
    _run(s, fn)


def test_shown_has_no_bare_tokens_but_a_url():
    a = applinks.make("A", True)
    out = applinks.shown({"app_links": [a]}, "https://x.ui.nabu.casa/")
    assert out[0]["url"] == f"https://x.ui.nabu.casa/energy_pilot/app/{a['token']}/" and "token" not in out[0]


def test_never_through_a_link():
    both = applinks.make("Tablet", True)
    for p in ("/api/diagnostics", "/api/replies", "/api/suggest", "/api/entity_info", "/api/report", "/api/app_links"):
        assert not applinks.allowed(both, "GET", p)
    assert applinks.allowed(both, "GET", "/api/overview") and applinks.allowed(both, "POST", "/api/control")
