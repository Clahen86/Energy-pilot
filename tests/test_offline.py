"""Without internet the plan runs on, and the user is told - and told when control has to wait for the cloud."""
import asyncio
from types import SimpleNamespace

import aiohttp

from energy_pilot.engine import Engine


def test_offline_timer():
    e = SimpleNamespace()
    Engine.net_failed(e, "weather")
    t0 = e.net_down_since
    Engine.net_failed(e, "spot")
    assert e.net_down_since == t0  # the first failure counts
    assert Engine.offline_for(e) is not None
    Engine.net_ok(e)
    assert Engine.offline_for(e) is None


def test_one_site_down_is_not_offline_242():
    e = SimpleNamespace()
    for _ in range(5):
        Engine.net_failed(e, "spot", aiohttp.ClientConnectorError(SimpleNamespace(ssl=None, host="x", port=443), OSError("down")))
    assert Engine.offline_for(e) is None  # only one site: the internet may well work


def test_site_answering_badly_is_not_offline_242():
    e = SimpleNamespace()
    bad = aiohttp.ClientResponseError(SimpleNamespace(real_url="x"), (), status=429)
    Engine.net_failed(e, "spot", bad)
    Engine.net_failed(e, "weather", ValueError("odd answer"))
    assert getattr(e, "net_down_since", None) is None


def test_two_sources_without_connection_is_offline_242():
    e = SimpleNamespace()
    Engine.net_failed(e, "spot", asyncio.TimeoutError())
    Engine.net_failed(e, "weather", aiohttp.ClientConnectorError(SimpleNamespace(ssl=None, host="x", port=443), OSError("no route")))
    assert Engine.offline_for(e) is not None
