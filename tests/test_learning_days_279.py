"""#279: the learning count shows the days seen so far, also before the first week (it stayed at 0/21)."""
from datetime import datetime, timedelta

from energy_pilot.blend import SolarModel


class W:
    def at(self, when):
        return {"sun": 300 if 9 <= when.hour <= 15 else 0, "cloud": 20, "temp": 5}


def test_sun_days_are_counted_before_the_model_trains():
    m = SolarModel()
    t0 = datetime(2026, 12, 18)
    pv = {t0 + timedelta(days=d, hours=h): 1.2 for d in range(3) for h in range(9, 16)}
    assert m.train(pv, W()) is False  # three days: too few to train
    assert m.days == 0 and m.seen == 3
