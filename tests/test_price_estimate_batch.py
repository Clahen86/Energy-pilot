"""The price model guesses many hours with one predict (one per hour held the app up seconds at night), and the same
hours asked again within 10 minutes get the last answer."""
from datetime import datetime, timedelta, timezone

from energy_pilot.blend import PriceModel


class Fake:
    calls = 0

    def predict(self, X):
        Fake.calls += 1
        return [sum(r) / 100 for r in X]


def test_many_at_once_is_the_same_as_one_by_one(tmp_path):
    m = PriceModel(tmp_path)
    t0 = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
    for i in range(24 * 10):
        m.hist[m.key(t0 - timedelta(hours=i + 1))] = 0.2 + (i % 24) / 100
    m.model = Fake()
    hours = [t0 + timedelta(hours=i) for i in range(12)]
    one = {h: m.ml(h, None) for h in hours}
    many = m._ml_many(hours, None)
    assert many and {h: v for h, v in one.items() if v is not None} == many
    Fake.calls = 0
    a = m.estimate(hours, None, 0.5)
    b = m.estimate(hours, None, 0.5)
    assert a == b and Fake.calls == 1
