"""#300: the card's "My bill" view - sensor.energipilot carries today's and the month's bill, in whole money units."""
from types import SimpleNamespace

from energy_pilot import cards, web


class Led:
    def summary(self, now, other=None):
        return {"today_detail": {"paid": 31.46, "earned": 2.2, "bought": 18.6}, "month_from": "2026-12-01"}


def _o(led=Led()):
    return SimpleNamespace(engine=SimpleNamespace(ledger=led), ha=SimpleNamespace(config={"time_zone": "Europe/Copenhagen", "country": "DK", "currency": "DKK"}))


def test_bill_rounded(monkeypatch):
    monkeypatch.setattr(web, "_bill", lambda o, g, now, c: {"so_far": 812.4, "kwh": 401.2, "whole": 1240.7})
    b = cards._bill(_o())
    assert b == {"today": 29, "today_kwh": 19, "month": 812, "month_kwh": 401, "whole": 1241, "currency": "DKK"}


def test_bill_without_ledger_or_failing(monkeypatch):
    assert cards._bill(SimpleNamespace(engine=None, ha=SimpleNamespace(config={}))) is None
    monkeypatch.setattr(web, "_bill", lambda *a: 1 / 0)
    assert cards._bill(_o()) is None


def test_bill_cost_when_not_split(monkeypatch):
    class L(Led):
        def summary(self, now, other=None):
            return {"today_detail": {"cost": 12.6, "bought": 7.0}}
    monkeypatch.setattr(web, "_bill", lambda *a: None)
    assert cards._bill(_o(L())) == {"today": 13, "today_kwh": 7, "month": None, "month_kwh": None, "whole": None, "currency": "DKK"}
