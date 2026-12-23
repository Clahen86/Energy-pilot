"""#320: the picked supply contract (Energy Knights Optima Online: EPEX x 1 + 1.2 c€) already adds its 0.012 - typed
again in transport it counted twice (16 cents where the bill says 14.7). Said, with a button to take it out."""
from types import SimpleNamespace

from energy_pilot.checks import be_twice

ENG = SimpleNamespace(ha=SimpleNamespace(config={"country": "BE"}))
TERMS = {"mult": 1.0, "add": 0.012}


def test_typed_twice_in_transport():
    st = {"be_buy_terms": TERMS, "transfer": {"day": 0.012, "night": 0.012, "from": 22}}
    x = be_twice(ENG, st)
    assert x and x[0]["key"] == "be_twice" and x[0]["vals"]["x"] == "1.2"
    assert x[0]["fix"] == {"transfer": {"day": None, "night": None, "from": 22}}


def test_typed_with_vat_and_in_the_surcharge():
    assert be_twice(ENG, {"be_buy_terms": TERMS, "price_fields_vat": True, "vat": 0.06, "transfer": {"day": 0.01272}})
    assert be_twice(ENG, {"be_buy_terms": TERMS, "markup": 0.012})[0]["fix"] == {"markup": None}


def test_not_when_right():
    assert be_twice(ENG, {"be_buy_terms": TERMS, "markup": 0.107}) == []
    assert be_twice(ENG, {"transfer": {"day": 0.012}}) == []  # no contract picked
    assert be_twice(SimpleNamespace(ha=SimpleNamespace(config={"country": "NL"})), {"be_buy_terms": TERMS, "markup": 0.012}) == []
