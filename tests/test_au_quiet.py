"""#112: Australia only warns of a changed source when it answered but couldn't be read - not for an empty postcode
or a lost network."""
import asyncio

import aiohttp

from energy_pilot import au_plans


class _R:
    def __init__(self, status, data):
        self.status, self._d = status, data

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def raise_for_status(self):
        if self.status != 200:
            raise aiohttp.ClientError(self.status)

    async def json(self, **_k):
        return self._d


class _S:
    def __init__(self, brands, plans, status=200, fail=False):
        self.brands, self.plans, self.status, self.fail = brands, plans, status, fail

    def get(self, url, **_k):
        if self.fail:
            raise aiohttp.ClientError("down")
        if url == au_plans.REGISTER:
            return _R(200, {"data": [{"brandName": b} for b in self.brands]})
        if url.endswith("/plans"):
            return _R(self.status, {"data": {"plans": self.plans}})
        return _R(200, {"data": {}})  # details nobody can price


PLAN = {"planId": "a", "brand": "x", "fuelType": "ELECTRICITY", "customerType": "RESIDENTIAL",
        "geography": {"includedPostcodes": ["3000"]}}


def run(s):
    return asyncio.run(au_plans.fetch(s, "3000", {}))


def test_no_plans_at_the_postcode_is_quiet():
    assert run(_S(["X"], [{**PLAN, "geography": {"includedPostcodes": ["6000"]}}])) == []


def test_no_network_is_quiet():
    assert run(_S(["X"], [], fail=True)) == []


def test_unreadable_source_is_told():
    assert run(_S([], [])) is None  # no retailers
    assert run(_S(["X"], [], status=404)) is None  # no list read
    assert run(_S(["X"], [PLAN])) is None  # listed, none priced
