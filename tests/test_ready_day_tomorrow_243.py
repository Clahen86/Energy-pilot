"""#243: at 12:35 "Ready by 13:00" meant today, and tomorrow wasn't on the day list - there was no way to choose it."""
import json
import re
import shutil
import subprocess
from datetime import date, datetime
from pathlib import Path

import pytest

from energy_pilot.engine import ready_day

HTML = (Path(__file__).parent.parent / "energy_pilot" / "energy_pilot" / "frontend" / "index.html").read_text(encoding="utf-8")


def _days(at, sel="", lang="en", now="2027-01-01T12:35:00"):
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    fn = re.search(r"^function readyDays\(.*?^}", HTML, re.S | re.M).group(0)
    code = (f'const L = {json.dumps(lang)}, esc = String, RDAY = {{en: {{next: "Next time"}}, nl: {{next: "Eerstvolgende"}}}};\n{fn}\n'
            f"console.log(readyDays({json.dumps(sel)}, {json.dumps(at)}, new Date({json.dumps(now)})))")
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout
    return re.findall(r'<option value="([^"]*)" ?(selected)?\s*>([^<]*)<', out)


def test_tomorrow_is_there_while_the_time_is_still_to_come_today():
    got = _days("13:00:00")
    assert got[0][2] == "Next time (today)" and [d[0] for d in got[1:]] == [f"2027-01-0{n}" for n in range(2, 8)]


def test_next_time_is_tomorrow_when_the_time_has_passed():
    for at in ("12:00", "12:35"):
        got = _days(at)
        assert got[0][2] == "Next time (tomorrow)" and got[1][0] == "2027-01-03" and len(got) == 6


def test_a_chosen_tomorrow_stays_on_the_list():
    got = _days("13:00", sel="2027-01-02", now="2027-01-01T14:00:00")
    assert ("2027-01-02", "selected") in [d[:2] for d in got]


def test_no_time_set_is_as_before_and_the_day_is_in_the_users_language():
    for at in ("", "null", "00:00:00"):
        got = _days(at)
        assert got[0][2] == "Next time" and got[1][0] == "2027-01-03"
    # (a node built with English only answers in English)
    known = subprocess.run(["node", "-p", "Intl.RelativeTimeFormat.supportedLocalesOf('nl').length"], capture_output=True, text=True).stdout.strip()
    assert _days("13:00", lang="nl")[0][2] == ("Eerstvolgende (vandaag)" if known == "1" else "Eerstvolgende (today)")


def test_the_plan_takes_tomorrow():
    assert ready_day("2027-01-02", datetime(2027, 1, 1, 12, 35)) == date(2027, 1, 2)
    assert ready_day("2027-01-02", datetime(2027, 1, 2, 0, 5)) is None  # the day itself: "next time" is today
