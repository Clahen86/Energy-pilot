"""The setup, proved: a read-only check of what Energy Pilot reads, on one screen (Control tab) - before and while it
steers. Each line is ok, or says what is off and which setting fixes it. Nothing is changed by it.

- the power adds up (sun + grid - battery = house, with or without the car);
- every chosen sensor is fresh (not unavailable, not stuck for hours);
- the battery level is a level (0-100 %);
- a price for now, and tomorrow's once it is out;
- a solar forecast, when there are panels;
- no sensor chosen for two different parts.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

POWER_ROLES = ("pv_power", "grid_power", "house_power", "battery_power", "ev_power")
STILL_S = 2 * 3600  # the battery's power on the same value (not 0) this long: not a measurement
STALE_S = 6 * 3600  # a power sensor that hasn't changed in hours (a dead integration keeps its last value)


def _age(state: dict[str, Any] | None, now: datetime) -> float | None:
    try:
        # When it was last heard from: a meter that reports the same value every minute is alive (#119) - its
        # last_changed stays old, its last_reported (else last_updated) doesn't
        s = state or {}
        t = datetime.fromisoformat(str(s.get("last_reported") or s.get("last_updated") or s.get("last_changed")))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return (now - t).total_seconds()


def run(ov: Any, now: datetime | None = None) -> list[dict[str, Any]]:
    """[{"key", "ok": True/False/None (unknown), "vals": {...}, "goto": settings section or None}]"""
    now = now or datetime.now(timezone.utc)
    st, roles = ov.ha.states, ov.roles()
    out: list[dict[str, Any]] = []
    f = ov.flow() or {}

    # 1. The power adds up: sun + grid - battery (charging +) is the house (or the house and the car)
    pv, grid, batt, house, ev = (f.get(k) for k in ("pv", "grid", "battery", "house", "ev"))
    if grid is not None and house is not None and roles.get("house_power"):  # (a house worked out from the others adds up by itself)
        # a battery another system runs (#119): its own power, added up (flow() gives a list of them)
        wpow = sum(float(w.get("power") or 0.0) for w in (f.get("watched") or []) if isinstance(w, dict))
        supply = (pv or 0.0) + grid - (batt or 0.0) - wpow
        gap = min(abs(supply - house), abs(supply - house - (ev or 0.0)))
        big = max(500.0, 0.3 * max(abs(supply), abs(house)))
        out.append({"key": "balance", "ok": gap <= big, "vals": {"gap": round(gap)}, "goto": "roles" if gap > big else None})

    # 2. Fresh sensors
    stale, gone = [], []
    for role, e in roles.items():
        if not e or not isinstance(e, str):
            continue
        s = st.get(e)
        if s is None or s.get("state") in ("unavailable", "unknown"):
            gone.append(e)
        elif role in POWER_ROLES and (a := _age(s, now)) is not None and a > STALE_S:
            # a power that is 0 at night (the sun) stays the same for hours: only a value that isn't 0
            try:
                if abs(float(s.get("state"))) > 0:
                    stale.append(e)
            except (TypeError, ValueError):
                pass
    out.append({"key": "fresh", "ok": not stale and not gone, "vals": {"list": ", ".join((gone + stale)[:3])},
                "goto": "roles" if gone or stale else None})

    # 2b. The battery's power moves: one that stands exactly still for hours on a value other than 0 is a limit or a
    # reference, not what the battery does (a Fronius "Referenz für Batterieleistungsbegrenzung", 10240 W, #322)
    if (be := roles.get("battery_power")) and isinstance(be, str) and (bs := st.get(be)):
        still = False
        try:
            if abs(float(bs.get("state"))) >= 1:
                t = datetime.fromisoformat(str(bs.get("last_changed")))
                t = t if t.tzinfo else t.replace(tzinfo=timezone.utc)
                still = (now - t).total_seconds() > STILL_S
        except (TypeError, ValueError):
            pass
        out.append({"key": "bstill", "ok": not still, "vals": {"w": bs.get("state")}, "goto": "roles" if still else None})

    # 2c. A sensor whose integration says it is another part (a Fronius "power load" chosen as the battery, #323)
    from .detect import BY_KEY

    reg = getattr(getattr(ov, "controller", None), "_ent_reg", None) or {}
    swapped = []
    for role, e in roles.items():
        if not isinstance(e, str) or not e:
            continue
        x = reg.get(e) or {}
        should = BY_KEY.get(f"{x.get('platform')}|{x.get('translation_key')}")
        if should and should != role:
            swapped.append((st.get(e) or {}).get("attributes", {}).get("friendly_name") or e)
    if any(BY_KEY.get(f"{x.get('platform')}|{x.get('translation_key')}") for x in reg.values() if isinstance(x, dict)):
        out.append({"key": "swap", "ok": not swapped, "vals": {"list": ", ".join(swapped[:3])}, "goto": "roles" if swapped else None})

    # 2d. A battery power that shows one direction only (a Fronius "Entladeleistung": 0 while it charges, #325) - only
    # said when it is so, with the sensor that shows both when the integration has one
    from .detect import one_way

    bp = roles.get("battery_power")
    paired = getattr(ov, "battery_pair", None)
    if isinstance(bp, str) and bp and not (callable(paired) and paired()) and one_way(bp, reg.get(bp) or {}, (st.get(bp) or {}).get("attributes", {}).get("friendly_name")):
        x = reg.get(bp) or {}
        right = next((k for k, y in reg.items() if isinstance(y, dict) and y.get("platform") == x.get("platform")
                      and y.get("translation_key") == "power_battery" and k in st), None) if x.get("platform") else None
        out.append({"key": "oneway", "ok": False, "goto": "roles",
                    "vals": {"name": (st.get(bp) or {}).get("attributes", {}).get("friendly_name") or bp,
                             "right": ((st.get(right) or {}).get("attributes", {}).get("friendly_name") or right) if right else ""}})

    # 3. The battery level
    soc = f.get("soc")
    if roles.get("battery_soc"):
        out.append({"key": "soc", "ok": soc is not None and 0 <= soc <= 100, "vals": {"soc": soc if soc is not None else "–"},
                    "goto": None if soc is not None and 0 <= soc <= 100 else "roles"})

    # 4. Prices
    info = getattr(ov, "price_info", None) or {}
    now_price = (getattr(ov.engine, "now_slot", None) or {}).get("price") if getattr(ov, "engine", None) else None
    out.append({"key": "price", "ok": now_price is not None and not info.get("none"),
                "vals": {"p": now_price if now_price is not None else "–",
                         "tomorrow": bool(now.astimezone().hour >= 14 and not info.get("tomorrow_missing"))},
                "goto": None if now_price is not None else "bolt"})

    # 5. A solar forecast when there are panels
    if roles.get("pv_power"):
        has = bool(roles.get("solar_today")) or getattr(ov, "sun_source", None) not in (None, "none")
        out.append({"key": "solar", "ok": has, "vals": {}, "goto": None if has else "roles"})

    # 6. One sensor in two parts
    seen: dict[str, str] = {}
    dup = []
    for role, e in roles.items():
        if not e or not isinstance(e, str) or role in ("solar_tomorrow",):
            continue
        if e in seen and {seen[e], role} != {"solar_today", "solar_tomorrow"}:
            dup.append(e)
        seen.setdefault(e, role)
    out.append({"key": "twice", "ok": not dup, "vals": {"list": ", ".join(dup[:2])}, "goto": "roles" if dup else None})
    return out
