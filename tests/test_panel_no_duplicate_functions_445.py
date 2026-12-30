"""#445: two `function fullRow` in the panel - the later one (the battery's) replaced the car's, its kWh field gone."""
import re
from collections import Counter
from pathlib import Path

PANEL = Path(__file__).resolve().parents[1] / "energy_pilot" / "energy_pilot" / "frontend" / "index.html"


def test_no_function_is_declared_twice():
    names = Counter(re.findall(r"^\s*(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(", PANEL.read_text(encoding="utf-8"), re.M))
    assert not [n for n, c in names.items() if c > 1]


def test_the_cars_kwh_field_has_its_own_row():
    s = PANEL.read_text(encoding="utf-8")
    assert "function evFullRow(v, attr, field)" in s and 'evFullRow(cv, `data-chgfull="${i}"`' in s
