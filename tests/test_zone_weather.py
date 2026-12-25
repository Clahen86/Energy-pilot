"""Tomorrow's price guess from the zone's own wind and sun (zonewx.py): it only gets a say where it hits better than
the guess as it was - it can never make the guess worse."""
import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot import zonewx
from energy_pilot.blend import Mixer, PriceModel

TZ = ZoneInfo("Europe/Copenhagen")


def test_the_zone_guess_earns_its_share_and_loses_it():
    m = Mixer({})
    for _ in range(13):
        m.update_zone("price", 0.05, 0.04, 30)
    assert m.zone_share("price") == 0.0  # not before 14 nights
    for _ in range(10):
        m.update_zone("price", 0.05, 0.04, 30)
    assert 0.4 < m.zone_share("price") < 0.62  # better: about its inverse-square share (0.61)
    for _ in range(40):
        m.update_zone("price", 0.04, 0.06, 30)
    assert m.zone_share("price") < 0.05  # worse here: back to (almost) nothing
    m2 = Mixer({})
    for _ in range(30):
        m2.update_zone("price", 0.05, 0.04, 3)  # too few days of zone weather behind the model
    assert m2.zone_share("price") == 0.0


class _Zone:
    width = 3

    def __init__(self, rows):
        self.rows = rows

    def at(self, k):
        return self.rows.get(k)


class _Model:
    def predict(self, X):
        return [0.5 for _ in X]


def _model_with_history(tmp_path):
    pm = PriceModel(tmp_path)
    t0 = datetime(2026, 12, 1, tzinfo=TZ)
    for i in range(24 * 20):
        t = t0 + timedelta(hours=i)
        pm.hist[pm.key(t)] = 0.2 + 0.1 * (t.hour >= 17)
    return pm, t0 + timedelta(days=20)


def test_the_estimate_moves_toward_the_zone_guess_only_by_its_share(tmp_path):
    pm, day = _model_with_history(tmp_path)
    hours = [day + timedelta(hours=h) for h in range(24)]
    pm.zone_wx = _Zone({pm.key(h): [10.0, 0.1, 50.0] for h in hours})
    pm.zone_model = _Model()
    before = pm.estimate(hours, None, 0.0, 0.0)
    pm._memo = None
    half = pm.estimate(hours, None, 0.0, 0.5)
    h = hours[18]
    assert abs(half[h] - (before[h] + 0.5 * (0.5 - before[h]))) < 1e-3
    made = pm.made[pm.key(h)]
    assert made["zone"] == 0.5 and made["base"] == before[h]  # both kept: scored on the same hours


def test_scored_on_the_same_hours(tmp_path):
    pm, day = _model_with_history(tmp_path)
    k = pm.key(day)
    pm.made[k] = {"simple": 0.3, "ml": None, "base": 0.3, "zone": 0.22}
    pm.hist[k] = 0.2
    pm.score(day + timedelta(hours=1))
    eb, ez = pm.zone_score
    assert abs(eb - 0.1) < 1e-9 and abs(ez - 0.02) < 1e-9


def test_no_zone_weather_is_the_guess_as_before(tmp_path):
    pm, day = _model_with_history(tmp_path)
    hours = [day + timedelta(hours=h) for h in range(24)]
    pm.zone_model = _Model()  # a model, but no zone weather for these hours
    pm.zone_wx = _Zone({})
    a = pm.estimate(hours, None, 0.0, 1.0)
    pm._memo, pm.zone_model = None, None
    assert a == pm.estimate(hours, None, 0.0, 1.0)


def test_zone_rows_from_open_meteo(tmp_path):
    zw = zonewx.ZoneWeather(None, "DK1", TZ, tmp_path)
    n = len(zonewx.POINTS["DK1"])
    place = {"hourly": {"time": ["2026-12-26T00:00", "2026-12-26T01:00"], "wind_speed_100m": [45.0, None],
                        "shortwave_radiation": [0.0, 0.0], "temperature_2m": [3.0, 3.0]}}
    assert zw._take([place] * n) == 1  # an hour with a place's wind missing is left out
    row = zw.at("2026-12-26T00")
    assert len(row) == zw.width and row[n] == 45.0 and row[n + 1] == 1.0  # full wind: full power
    assert zw._take([place] * (n - 1)) == 0  # not every place answered: nothing taken


def test_fetched_every_six_hours_and_kept(tmp_path):
    calls = []

    class Resp:
        def __init__(self, data):
            self.data = data

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def raise_for_status(self):
            pass

        async def json(self):
            return self.data

    n = len(zonewx.POINTS["DK2"])
    today = datetime.now(TZ).date()

    class Session:
        def get(self, url, params=None, timeout=None):
            calls.append(url)
            t = (today - timedelta(days=5) if "historical" in url else today).isoformat() + "T12:00"
            return Resp([{"hourly": {"time": [t], "wind_speed_100m": [20.0], "shortwave_radiation": [100.0], "temperature_2m": [5.0]}}] * n)

    zw = zonewx.ZoneWeather(Session(), "DK2", TZ, tmp_path)
    assert asyncio.run(zw.refresh()) and len(calls) == 2  # the archive once, then the forecast
    assert not asyncio.run(zw.refresh()) and len(calls) == 2  # within 6 hours: kept
    again = zonewx.ZoneWeather(Session(), "DK2", TZ, tmp_path)
    assert len(again.rows) == 2 and again._archived  # from disk after a restart
    assert zonewx.ZoneWeather(Session(), "DK1", TZ, tmp_path).rows == {}  # another zone: not its weather
    assert zonewx.zone_for("XX") is None


def test_the_zone_model_trains_on_the_hours_with_zone_weather(tmp_path, monkeypatch):
    import sys
    import types

    seen = {}

    class HGB:
        def __init__(self, **kw):
            pass

        def fit(self, X, y):
            seen["X"], seen["y"] = X, y
            return self

    sk = types.ModuleType("sklearn")
    ens = types.ModuleType("sklearn.ensemble")
    ens.HistGradientBoostingRegressor = HGB
    monkeypatch.setitem(sys.modules, "sklearn", sk)
    monkeypatch.setitem(sys.modules, "sklearn.ensemble", ens)
    pm, day = _model_with_history(tmp_path)
    t0 = day - timedelta(days=10)
    pm.zone_wx = _Zone({pm.key(t0 + timedelta(hours=i)): [10.0, 0.1, 50.0] for i in range(24 * 10)})
    pm._train_zone(TZ)
    assert pm.zone_model is not None and pm.zone_days == 10
    assert len(seen["X"]) == len(seen["y"]) == 240 and len(seen["X"][0]) == 8 + 3  # EP's own features + the zone's
    pm.zone_wx = _Zone({pm.key(t0 + timedelta(hours=i)): [10.0, 0.1, 50.0] for i in range(24 * 5)})
    pm._train_zone(TZ)
    assert pm.zone_model is None  # under a week of it: not yet
