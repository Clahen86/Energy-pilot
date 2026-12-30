"""#448: "Show car" set to an extra charger (no list of cars) while it isn't plugged in showed a parked car - no
"at most" kWh field, no ready time. Without a list of cars the charger is its car: its own card, plugged in or not."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).parent
HTML = HERE.parent / "energy_pilot" / "energy_pilot" / "frontend" / "index.html"
CARD = HERE.parent / "energy_pilot" / "energy_pilot" / "frontend" / "energipilot-card.js"


@pytest.fixture(scope="module")
def seen():
    if not shutil.which("node"):
        pytest.skip("node not installed")
    out = subprocess.run(["node", str(HERE / "car_lock_448.cjs"), str(HTML)], capture_output=True, text=True, timeout=60)
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_an_unplugged_extra_charger_keeps_its_kwh_field_and_ready_time(seen):
    assert seen["Garage A"] == {"cap": True, "ready": True}
    assert seen["Garage B"] == {"cap": True, "ready": True}


def test_the_first_charger_keeps_its_field_plugged_in_or_not(seen):
    assert seen["Bilen"]["cap"] and seen["mainUnplugged"]["cap"]


def test_the_card_finds_an_extra_charger_by_its_name_without_a_list_of_cars():
    assert "!cv.car && is({ name: cv.name })" in CARD.read_text(encoding="utf-8")
