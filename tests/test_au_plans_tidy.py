"""Australia (#112): one network's plans, no duplicates, same-named plans told apart."""
from energy_pilot import au_plans


def _p(brand, dist):
    return {"brand": brand, "geography": {"distributors": dist}}


def test_border_postcode_keeps_the_main_network():
    plans = [_p("a", ["Ausgrid"]), _p("b", ["Ausgrid"]), _p("c", ["Evoenergy"]), _p("d", [])]
    assert [p["brand"] for p in au_plans.one_network(plans)] == ["a", "b", "d"]


def test_duplicates_go_and_same_names_get_their_daily_charge():
    a = {"supplier": "AGL", "name": "Value Saver", "monthly": 30.4, "fit": 0.05, "periods": [1]}
    b = dict(a)
    c = {**a, "monthly": 45.6}
    out = au_plans.tidy([a, b, c])
    assert [d["name"] for d in out] == ["Value Saver · $1.00/day", "Value Saver · $1.50/day"]
