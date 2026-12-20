"""#275: a Belgian supply deal from VREG's list (a x Belpex + z), and an EPEX Spot sensor taken as the bare market
price - transport, levies and the deal added as with Energy Pilot's own spot prices."""
from pathlib import Path

from energy_pilot import sources, vreg

CSV = """kaart_sha256,herkomst,vreg_id,leverancier,product,segment,energie,kaartmaand,richting,onderdeel,index_naam,index_op_kaart,a,z,inbegrepen_bge_ct_kwh,controle,uitkomst,kaartregel
x,laatste,1,Acme,Dyn,Woning,Elektriciteit,2026-12-01,afname,enkelvoudig,EPEX SPOT Belgium/Belpex (kwartier),Belpex,0.102,1.5,,,,
x,laatste,2,Acme,Vast,Woning,Elektriciteit,2026-12-01,afname,enkelvoudig,M Belpex,Belpex,0.11,2,,,,
x,laatste,3,Acme,Inj,Woning,Elektriciteit,2026-12-01,injectie,enkelvoudig,EPEX SPOT Belgium/Belpex (kwartier),Belpex,0.09,-1,,,,
"""


def test_supply_deals_only_on_each_slot():
    buy = {k: d for k, d in vreg.parse(CSV, "afname").items() if d["dynamic"]}
    assert list(buy) == ["1"]
    assert vreg.buy_terms(buy["1"]) == {"mult": 1.02, "add": 0.015}
    assert vreg.buy_terms(vreg.parse(CSV, "afname")["2"]) is None
    assert list(vreg.parse(CSV)) == ["3"]


def test_deal_in_the_consumer_price():
    s = {"vat": 0.06, "transfer": {"day": 0.117, "night": 0.117}, "be_buy_terms": {"mult": 1.02, "add": 0.015, "id": "1"}}
    p = sources.consumer_price(100.0, 12, s, "BE")
    base = sources.transfer_at(s, 12, "BE") or 0.0
    assert p == round((0.1 * 1.02 + base + 0.015) * 1.06, 4)


def test_epex_spot_market_price_is_bare():
    from energy_pilot.overview import Overview

    class HA:
        config = {"country": "BE"}
        states = {"sensor.epex_spot_data_price": {"state": "0.1", "attributes": {}},
                  "sensor.epex_spot_data_net_price": {"state": "0.3", "attributes": {}}}

    class Ctl:
        _ent_reg = {"sensor.epex_spot_data_price": {"platform": "epex_spot"}, "sensor.epex_spot_data_net_price": {"platform": "epex_spot"}}

    import tempfile

    ov = Overview(HA(), Path(tempfile.mkdtemp()))
    ov.controller = Ctl()
    ov.settings.setdefault("roles", {})["price"] = "sensor.epex_spot_data_price"
    ov.settings["be_buy_terms"] = {"mult": 1.02, "add": 0.015, "id": "1"}
    assert ov.bare_spot() and ov.spot_factor() == 1.02
    ov.settings["roles"]["price"] = "sensor.epex_spot_data_net_price"
    assert not ov.bare_spot() and ov.spot_factor() == 1.0
