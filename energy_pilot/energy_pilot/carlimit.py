"""The car's own charge limit (#171): a car that stops at its own limit (a Škoda at 80 %) ignores Energy Pilot's target
of 100 % for a trip. Energy Pilot finds that limit - a number in % on the car's own device, named like a charge limit -
and raises it to its target while the car is plugged in, and puts the owner's own limit back when the car is unplugged
(or the target is lower again). It only raises: a target below the car's limit is reached by stopping the charging.
"""

from __future__ import annotations

import re
from typing import Any

WORDS = re.compile(r"charge[ _]?limit|charging[ _]?limit|charge[ _]?target|target[ _]?soc|soc[ _]?limit|max[ _]?charge[ _]?level|charge[ _]?level[ _]?limit|"
                   r"laadlimiet|opladningsgr|ladningsgr|laad[ _]?limiet|ladegr(ae|æ)nse|ladegrense|laddgr(a|ä)ns|ladelimit|ladeziel|ladegrenze|limite[ _]?de[ _]?charge|"
                   r"target[ _]?battery|battery[ _]?target|max[ _]?soc", re.I)
NOT = re.compile(r"current|ampere|_a$|power|minimum|min_|reserve|departure_?temp|climate", re.I)


def find(states: dict[str, Any], registry: list[dict[str, Any]], soc_entity: str | None) -> str | None:
    """The car's charge-limit number: on the same device as the car's battery level, in %, named like a limit."""
    if not soc_entity:
        return None
    by_id = {e.get("entity_id"): e for e in registry or []}
    dev = (by_id.get(soc_entity) or {}).get("device_id")
    if not dev:
        return None
    for e in sorted(registry or [], key=lambda x: x.get("entity_id") or ""):
        eid = e.get("entity_id") or ""
        if e.get("device_id") != dev or not eid.startswith("number.") or eid not in states:
            continue
        a = (states[eid].get("attributes") or {})
        text = f"{eid} {a.get('friendly_name', '')} {e.get('translation_key') or ''} {e.get('original_name') or ''}"
        if str(a.get("unit_of_measurement") or "") == "%" and WORDS.search(text) and not NOT.search(text):
            return eid
    return None


def _num(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def calls(entity: str | None, states: dict[str, Any], plugged: bool, target: float | None, mem: dict[str, Any]) -> list[dict[str, Any]]:
    """What to write now. mem keeps the owner's own limit while it is raised ({"entity", "own"})."""
    if not entity or entity not in states:
        return []
    st = states[entity]
    cur = _num(st.get("state"))
    if cur is None:
        return []
    a = st.get("attributes") or {}
    lo, hi = _num(a.get("min")) or 0.0, _num(a.get("max")) or 100.0
    step = _num(a.get("step")) or 1.0
    own = mem.get("own") if mem.get("entity") == entity else None
    if plugged and target is not None and target > (own if own is not None else cur) + 0.5:
        want = min(hi, max(lo, round(round(float(target) / step) * step, 2)))
        if own is None:
            mem.update({"entity": entity, "own": cur})  # the owner's own limit, before it is raised
        if abs(cur - want) < step / 2:
            return []
        return [{"domain": "number", "service": "set_value", "data": {"entity_id": entity, "value": want}}]
    if own is not None:  # unplugged (or the target is the owner's again): the owner's own limit back
        if abs(cur - own) < step / 2:
            mem.clear()
            return []
        return [{"domain": "number", "service": "set_value", "data": {"entity_id": entity, "value": own}}]
    return []
