"""Belgium: the user's feed-in deal from VREG's open data - a x Belpex (EUR/MWh) + z (c€/kWh)."""
from datetime import datetime, timedelta, timezone

from energy_pilot import vreg

HEAD = "kaart_sha256,herkomst,vreg_id,leverancier,product,segment,energie,kaartmaand,richting,onderdeel,index_naam,index_op_kaart,a,z,inbegrepen_bge_ct_kwh,controle,uitkomst,kaartregel\n"
CSV = HEAD + "\n".join([
    "x,h,1,Bolt,Bolt Dynamisch,Woning,Elektriciteit,2026-10-01,injectie,enkelvoudig,EPEX SPOT Belgium/Belpex (kwartier),,0.1,-2,,w,g,r",
    "x,h,1,Bolt,Bolt Dynamisch,Woning,Elektriciteit,2026-11-01,injectie,enkelvoudig,EPEX SPOT Belgium/Belpex (kwartier),,0.098,-1.5,,w,g,r",
    "x,h,2,Engie,Flow,Woning,Elektriciteit,2026-11-01,injectie,dag,M EPEX Spot Belgium/Belpex SPP_BE (kwartier),,0.1,-2,,w,g,r",
    "x,h,3,Engie,Pro,Onderneming,Elektriciteit,2026-11-01,injectie,enkelvoudig,EPEX SPOT Belgium/Belpex (kwartier),,0.1,-2,,w,g,r",
    "x,h,4,Luminus,Basic,Woning,Elektriciteit,2026-11-01,afname,enkelvoudig,EPEX SPOT Belgium/Belpex (kwartier),,0.1,2,,w,g,r",
])
T0 = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)
SPOT = {T0: 0.08, T0 + timedelta(minutes=15): 0.12}


def test_parse_keeps_households_feed_in_newest_card():
    d = vreg.parse(CSV)
    assert set(d) == {"1", "2"}  # not the business deal, not the buying one
    assert d["1"]["a"] == 0.098 and d["1"]["z"] == -1.5 and d["1"]["dynamic"]
    assert not d["2"]["dynamic"]  # a month's solar-weighted average


def test_dynamic_deal_follows_each_slot():
    out = vreg.sell_prices({"a": 0.1, "z": -2, "dynamic": True}, SPOT)
    assert out[T0] == 0.06 and out[T0 + timedelta(minutes=15)] == 0.1  # 0.1 x 80 - 2 = 6 c€; 0.1 x 120 - 2 = 10 c€


def test_average_deal_pays_the_same_every_slot():
    out = vreg.sell_prices({"a": 0.1, "z": -2, "dynamic": False}, SPOT)
    assert set(out.values()) == {0.08}


def test_catalog_sorted_by_company():
    assert [c["company"] for c in vreg.catalog(vreg.parse(CSV))] == ["Bolt", "Engie"]
