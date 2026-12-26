"""#359: a Sungrow's chosen battery power read 0 W while the level fell from 98 to 20 % - the self-test saw no reaction.
The setup check says the sensor shows only one way."""
from energy_pilot.checks import one_way


def _rows(pairs):
    return [{"t": i * 300, "soc": s, "battery": b} for i, (s, b) in enumerate(pairs)]


def test_only_charging_shown():
    rows = _rows([(20, 5700), (28, 5700), (36, 0), (30, 0), (24, 0), (18, 0)])
    assert one_way(rows) == "discharge"


def test_unsigned_sensor_always_plus():
    rows = _rows([(90, 1500), (80, 1500), (70, 1400)])
    assert one_way(rows) == "discharge"


def test_both_ways_shown_or_little_change():
    assert one_way(_rows([(20, 3000), (60, 3000), (50, -2000), (30, -2000)])) is None
    assert one_way(_rows([(50, 0), (45, 0), (52, 0)])) is None  # too little to tell
    assert one_way([]) is None


def test_only_discharging_shown():
    assert one_way(_rows([(80, -2000), (72, -2000), (72, 0), (78, 0), (84, 0)])) == "charge"


def test_a_glitch_is_no_stretch():
    assert one_way(_rows([(20, -100), (51, -100), (51, -100), (20, -100)])) is None  # a level that jumped and back
