"""#227: a watched battery giving a fixed power (Tibber's Grid Reward, a steady 1 kW) kept ours waiting while the house
bought for hours. On "normal", once the house has bought over 100 W for 90 s, the hold lets go."""
from energy_pilot import control as C


def _ctl():
    return C.Controller.__new__(C.Controller)


def flow(grid, watched=-1050):
    return {"grid": grid, "watched": [{"power": watched}]}


def test_the_hold_lets_go_after_the_house_keeps_buying(monkeypatch):
    t = [1000.0]
    monkeypatch.setattr("time.monotonic", lambda: t[0])
    c = _ctl()
    assert c._watched_gives(flow(-300), 0, "normal") is True  # it starts: the grid sells what the watched one gives
    t[0] += 10
    assert c._watched_gives(flow(250), 0, "normal") is True  # buying - but not long yet
    t[0] += 60
    assert c._watched_gives(flow(250), 0, "normal") is True
    t[0] += 40  # 100 s of buying
    assert c._watched_gives(flow(250), 0, "normal") is False  # ours cover the rest now
    t[0] += 10
    assert c._watched_gives(flow(110), -200, "normal") is False  # ours give: no hold again
    t[0] += 10
    assert c._watched_gives(flow(-300), 0, "normal") is True  # selling again: held again


def test_a_short_buy_or_a_charge_keeps_the_hold(monkeypatch):
    t = [0.0]
    monkeypatch.setattr("time.monotonic", lambda: t[0])
    c = _ctl()
    c._watched_gives(flow(-300), 0, "normal")
    t[0] += 30
    c._watched_gives(flow(400), 0, "normal")
    t[0] += 30
    assert c._watched_gives(flow(-50), 0, "normal") is True  # the buying stopped: the clock starts over
    t[0] += 80
    assert c._watched_gives(flow(400), 0, "normal") is True
    c2 = _ctl()
    c2._watched_gives(flow(-300), 0, "charge")
    t[0] += 500
    assert c2._watched_gives(flow(400), 0, "charge") is True  # charging from the grid on purpose: never let go
