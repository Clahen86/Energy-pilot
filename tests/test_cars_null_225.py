"""#225: quick taps on the car colours queued several saves; one sent the newest list and cleared the draft, the next
posted {cars: null} and the whole car list was gone."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1] / "energy_pilot" / "energy_pilot"


def test_a_queued_save_with_no_draft_sends_nothing():
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    body = html[html.index("const saveCars = (l) =>"):]
    body = body[:body.index("$(\"[data-caradd]\")")]
    guard = body.index("if (!Array.isArray(window._carsDraft)) return;")
    assert guard < body.index('api("/api/settings", { cars: window._carsDraft })')


def test_the_server_never_takes_a_null_car_list():
    src = (ROOT / "web.py").read_text(encoding="utf-8")
    assert re.search(r'if "cars" in body and not isinstance\(body\["cars"\], list\):\s+body\.pop\("cars"\)', src)
