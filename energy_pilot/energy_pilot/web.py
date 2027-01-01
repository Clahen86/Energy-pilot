"""The panel (served through Home Assistant's ingress, or on its own port in Docker) and its small API."""

from __future__ import annotations

import asyncio
import base64
import hmac
import logging
import os
import secrets
import time

from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo
from pathlib import Path

from aiohttp import web

from . import applinks
from . import safefile
from . import adapters
from .overview import Overview
from .runner import CONTROL, OFF, SHADOW, Runner

FRONTEND = Path(__file__).parent / "frontend"


# Where "Send to the developer" goes (report-worker/worker.js on Cloudflare). Empty: the button falls back to a
# GitHub issue and the diagnostics download.
REPORT_URL = os.environ.get("EP_REPORT_URL", "https://ep-reports.clahen86.workers.dev")


def _ev_grid_found(overview: Any) -> bool | None:
    """What was learned of the grid meter and the car (evgrid.py): True = it sees the car, False = it doesn't, None =
    not enough charging seen yet."""
    from .evgrid import CLEAR, outside

    votes = ((getattr(getattr(overview.engine, "learning", None), "state", None) or {}).get("ev_grid") or {}) if overview.engine else {}
    if outside(votes):
        return False
    return True if int(votes.get("in") or 0) >= CLEAR else None


def _meterless_ask(overview: Any, follow: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The battery stood still for 10 minutes while it should cover the house (checks.FollowWatch, only in control):
    for one that can follow the house itself (a Marstek), the question whether it has a meter of its own - with the
    choice as the fix. Asked, never claimed: a metered one in its app's manual mode stands still too (#138)."""
    try:
        from . import adapters

        c = getattr(overview, "controller", None)
        prof = adapters.PROFILES.get((c.profile_key("battery") if c else None) or "") or {}
        if any(x.get("key", "").startswith("follow_discharge") for x in follow) and prof.get("follow_start") \
                and not overview.settings.get("follow_house"):
            return follow + [{"key": "meterless", "level": "info", "vals": {}, "fix": {"follow_house": True}, "goto": "battery"}]
    except Exception:  # noqa: BLE001 - only a question
        pass
    return follow


def _bill(overview: Any, g: dict[str, Any], now: Any, country: str | None) -> dict[str, Any] | None:
    """This month's electricity bill so far, and the whole month expected: the power (measured, at the real prices),
    the supplier's part of it, the subscriptions (supplier, grid company, Energinet) and what was sold. Each fixed sum
    only when it is really known - what isn't is named, never guessed."""
    import calendar

    try:
        if not g or not g.get("month_from"):
            return None
        from datetime import datetime as _d

        start = _d.fromisoformat(g["month_from"]).replace(tzinfo=now.tzinfo)
        dim = calendar.monthrange(now.year, now.month)[1]
        covered = max(0.5, (now - start).total_seconds() / 86400)
        split = bool(g.get("month_split"))
        paid = float(g.get("month_paid") or 0) if split else float(g.get("month_cost") or 0)
        earned = float(g.get("month_earned") or 0) if split else 0.0
        subs: list[dict[str, Any]] = []
        missing: list[str] = []
        markup = None
        tf, cur = getattr(overview, "tariffs", None), overview.settings.get("tariff_current")
        if tf and cur:
            o = next((x for x in tf.offers() if x["id"] == cur), None)
            if o:
                from .tariffs import dk_part

                parts = {round(dk_part(o, h), 4) for h in range(24)}
                if len(parts) == 1:  # the same all day: exact. By the hour it depends on when it was bought - not shown
                    markup = round(parts.pop() * float(g.get("month_kwh") or 0), 2)
                subs.append({"kind": "supplier", "name": o["supplier"], "kr": float(o.get("monthly") or 0)})
            elif (u := (tf.c.get("uk") or {}).get(cur)) and u.get("standing") is not None:
                subs.append({"kind": "supplier", "name": u.get("name") or "Octopus", "kr": round(u["standing"] * dim, 2)})
        ask = pick = None
        if country == "DK":
            gc = getattr(overview, "gridco", None)
            found = (gc.c.get("found") if gc else None) or {}
            gln = overview.settings.get("grid_gln") or ((found.get("best") or {}).get("gln") if found.get("sure") else None)
            sub = gc.subscription(gln, bool(overview.role("pv_power")), now) if gc and gln else None
            if sub:
                name = next((x["name"] for x in gc.names() if x["gln"] == gln), "") or (found.get("best") or {}).get("name", "")
                subs.append({"kind": "grid", "name": name, "kr": sub["kr"]})
            else:
                missing.append("grid")
                if gc and found.get("best") and not overview.settings.get("grid_gln"):
                    ask = {"best": found["best"], "all": gc.names()}
            # always a way to pick or correct it
            pick = {"gln": gln, "all": gc.names()} if gc and gc.names() else None
            from .gridco import tso_month

            subs.append({"kind": "tso", "name": "Energinet", "kr": tso_month(now.year, gc.energinet(now) if gc else None)})
        # The owner's own fixed costs a day, read off their bill (#145: Dutch transport costs, a fixed supplier fee and
        # the tax rebate - which may make it negative). Only where Energy Pilot doesn't fetch them itself.
        own_ok = country != "DK"
        own_day = overview.settings.get("bill_fixed_day") if own_ok else None
        if isinstance(own_day, (int, float)):
            subs.append({"kind": "own", "name": "", "kr": round(float(own_day) * dim, 2)})
        elif own_ok and (sc := octopus_standing(getattr(getattr(overview, "ha", None), "states", None) or {})) is not None:
            # Octopus Energy's own standing charge a day (#347): read from the integration, so a new one counts by itself
            subs.append({"kind": "supplier", "name": "Octopus", "kr": round(sc * dim, 2)})
        if not any(x["kind"] in ("supplier", "own") for x in subs):
            missing.append("supplier")
        fixed = sum(x["kr"] for x in subs)
        so_far = paid - earned + fixed * min(1.0, covered / dim)
        whole = (paid - earned) / covered * dim + fixed if covered >= 3 else None
        lo = hi = None
        # Better: the last 14 days' rate for the days left, with the home's own tie to the season (billfc.py)
        eng = getattr(overview, "engine", None)
        try:
            from . import billfc

            led = (getattr(getattr(eng, "ledger", None), "state", None) or {}).get("days") or {}
            wx = billfc.daily_weather(getattr(getattr(eng, "weather", None), "hours", None) or {})
            fc = billfc.month_end(led, now, paid - earned, fixed, dim, wx, getattr(eng, "bill_normals", None))
            if fc:
                whole, lo, hi = fc["whole"], fc["lo"], fc["hi"]
        except Exception:  # noqa: BLE001 - the run-rate stands
            logging.getLogger(__name__).debug("Bill forecast failed", exc_info=True)
        return {"lo": lo, "hi": hi, "from": g["month_from"], "days": dim, "covered": round(covered, 1), "kwh": round(float(g.get("month_kwh") or 0), 1),
                "paid": round(paid, 2), "earned": round(earned, 2), "markup": markup, "subs": subs, "fixed": round(fixed, 2),
                "so_far": round(so_far, 2), "whole": round(whole, 2) if whole is not None else None, "missing": missing, "ask": ask, "pick": pick,
                "own_ok": own_ok, "own_day": own_day if isinstance(own_day, (int, float)) else None}
    except Exception:  # noqa: BLE001 - only shown
        logging.getLogger(__name__).debug("Bill failed", exc_info=True)
        return None


def octopus_standing(states: dict[str, Any]) -> float | None:
    """The electricity import meter's standing charge a day, from the Octopus Energy integration (GBP or EUR a day) -
    None when there is none. An export meter and gas are left out."""
    for e, st in (states or {}).items():
        if not (e.startswith("sensor.octopus_energy_electricity_") and e.endswith("_current_standing_charge")) or "export" in e:
            continue
        a = (st or {}).get("attributes") or {}
        if a.get("is_export"):
            continue
        try:
            v = float((st or {}).get("state"))
        except (TypeError, ValueError):
            continue
        if 0 <= v < 10:
            return v
    return None


def _forecast(b: dict[str, Any]) -> list[dict[str, Any]]:
    """The plan for the next 24 hours, slot by slot, for the companion's plan sensor (#119): the battery's level at the
    start, and the average kW of the battery (+ charging), the grid (+ buying), the house and the sun."""
    h = (b.get("slot_min") or 60) / 60
    out = []
    for s in (b.get("steps") or [])[: int(24 / h)]:
        g, sun, house = float(s.get("grid") or 0.0), float(s.get("sun") or 0.0), float(s.get("house") or 0.0)
        out.append({"t": s.get("t"), "soc": round(float(s["soc"]), 1) if s.get("soc") is not None else None,
                    "battery_kw": round((g + sun - house) / h, 2), "grid_kw": round(g / h, 2), "house_kw": round(house / h, 2),
                    "sun_kw": round(sun / h, 2), "price": s.get("price")})
    return out


def _role_values(overview: Any) -> dict[str, str]:
    out = {}
    for r, e in overview.roles().items():
        st = overview.ha.states.get(e) if isinstance(e, str) else None
        if not st:
            continue
        v, unit = str(st.get("state") or ""), str((st.get("attributes") or {}).get("unit_of_measurement") or "")
        try:
            x = float(v)
            v = f"{x:.0f}" if abs(x) >= 100 or x == int(x) else f"{x:.1f}" if abs(x) >= 10 else f"{x:.2f}"
        except ValueError:
            v = v[:24]
        out[r] = f"{v} {unit}".strip()
    return out


def _pt_areas(overview: Any, country: str, lat: Any, lon: Any) -> dict[str, Any] | None:
    """Flanders' areas for a house in Flanders: this year's fetched from the regulator, else the built-in ones."""
    from datetime import datetime as _d

    from .powertariff import flanders

    base = flanders(country, lat, lon)
    if not base:
        return None
    at = getattr(overview, "autotariffs", None)
    live = at.flanders(_d.now().year) if at else None
    return {**base, "areas": live["areas"], "year": live["year"], "src": "vnr"} if live else {**base, "src": "list"}


def _pt_companies(overview: Any) -> dict[str, Any]:
    """Sweden: the plans the grid companies publish themselves (RISE, fetched daily), then the built-in list for the
    companies that don't publish yet."""
    from .powertariff import SE_COMPANIES, SE_UPDATED

    at = getattr(overview, "autotariffs", None)
    import re as _re

    live = (at.sweden() or {}).get("plans", []) if at else []
    norm = lambda n: _re.sub(r"\s+ab$", "", n.strip().lower())  # noqa: E731
    have = {norm(p["company"]) for p in live}
    rest = [{**c, "src": "list"} for c in SE_COMPANIES
            if not any(norm(c["name"]).startswith(h) or h.startswith(norm(c["name"])) for h in have)]
    return {"updated": SE_UPDATED, "list": [{**p, "src": "rise"} for p in live] + rest}


def _share_facts(eng: Any) -> dict[str, Any]:
    """What Energy Pilot has learned about the house, for the picture to share - each only once it is really known."""
    out: dict[str, Any] = {}
    try:
        st = eng.learning.state
        out["days"] = len(st.get("reports") or [])
        if out["days"] >= 7 and eng.ov.role("pv_power"):
            sun = float((st.get("solar_bias") or {}).get("clear") or 0)
            out["sun"] = round(sun, 2) if 0 < sun and abs(sun - 1.0) > 0.01 else None  # 1.0 is where it starts: not learned
        cyc = getattr(eng, "cycles", None)
        out["eff"] = round(cyc.round_trip(), 2) if cyc is not None and cyc.round_trip() is not None else None
        by: dict[int, list[float]] = {}
        for k, v in (st.get("house_hist") or {}).items():
            by.setdefault(int(k[11:13]), []).append(float(v))
        if len(by) == 24 and min(len(v) for v in by.values()) >= 5:
            out["house"] = [round(sum(v) / len(v), 2) for _, v in sorted(by.items())]
        need = sorted(float(x) for x in ((st.get("habits") or {}).get("need") or []) if x)
        out["car"] = round(need[len(need) // 2]) if len(need) >= 3 else None
    except Exception:  # noqa: BLE001 - only a picture
        pass
    return out


def _fixed_lines(overview: Overview) -> list:
    """What was mended by itself, and the shared fixes from other installations in use here."""
    a = getattr(overview, "autofix", None)
    lines = a.lines() if a else []
    c = overview.controller
    for k, f in ((c.__dict__.get("community_used") or {}) if c else {}).items():
        lines.append({"key": f"community|{k}", "what": "community", "from": f["from"], "to": f["to"], "intent": f["intent"], "t": 0})
    return lines


ASK_AGAIN_S = 14 * 86400  # a skipped self-test is offered again after two weeks


def test_skipped(v: object, now: float | None = None) -> bool:
    """Skipped the self-test: for good when it was skipped before this came (True), else for two weeks."""
    import time

    if isinstance(v, bool) or v is None:
        return bool(v)
    try:
        return (now or time.time()) - float(v) < ASK_AGAIN_S
    except (TypeError, ValueError):
        return False


def _tested(overview: Overview) -> dict | None:
    """The last self-test in short, for the status light: none / ok / fixed / failed, and whether it runs."""
    t = getattr(overview, "selftest", None)
    if not t:
        return None
    st = t.state
    res = st.get("results") or []
    running = bool(t._task and not t._task.done())
    if not res and not running:
        return {"result": "none", "skipped": test_skipped(overview.settings.get("test_skipped"))}
    worst = "failed" if any(r["result"] == "failed" for r in res) else "fixed" if any(r["result"] == "fixed" for r in res) else "ok"
    return {"result": worst, "running": running, "report_url": t.report_url() if res and worst == "failed" else None}


def panel_password(data_dir: Path) -> str | None:
    """In Docker the panel is on its own port with no login in front: it gets a password (EP_PASSWORD, or one made
    once and written to the log). The add-on is reached only through Home Assistant's own login (ingress)."""
    if os.environ.get("SUPERVISOR_TOKEN"):
        return None
    if pw := os.environ.get("EP_PASSWORD"):
        return pw
    f = data_dir / "panel_password"
    try:
        pw = f.read_text().strip()
    except OSError:
        pw = ""
    if not pw:
        pw = secrets.token_urlsafe(12)
        try:
            safefile.write(f, pw)
        except OSError:
            pass
    logging.getLogger(__name__).warning("Panel password (any user name; set EP_PASSWORD to choose your own): %s", pw)
    return pw


def _auth_ok(header: str | None, password: str) -> bool:
    if not header or not header.lower().startswith("basic "):
        return False
    try:
        given = base64.b64decode(header[6:]).decode().split(":", 1)[1]
    except (ValueError, IndexError, UnicodeDecodeError):
        return False
    return hmac.compare_digest(given.encode(), password.encode())


# The add-on: only Home Assistant itself (the companion integration, 172.30.32.1) and the Supervisor's ingress
@web.middleware
async def _static_cache(request: web.Request, handler):
    """Pictures and scripts asked for with a version (?v=…) never change under that address: kept by the browser for
    a year - a new version has a new address (#216)."""
    resp = await handler(request)
    if request.path.startswith("/static/") and request.query.get("v") and getattr(resp, "status", 200) == 200:
        try:
            resp.headers["Cache-Control"] = "private, max-age=31536000, immutable"
        except Exception:  # noqa: BLE001
            pass
    return resp


@web.middleware
async def _gzip(request: web.Request, handler):
    """The bigger answers (the overview every few seconds, the settings) sent compressed when the browser takes it -
    a fifth of the size over a phone's line or Nabu Casa (#216)."""
    resp = await handler(request)
    try:
        if isinstance(resp, web.Response) and not resp.prepared and resp.body is not None and len(resp.body) > 4096 \
                and "gzip" in request.headers.get("Accept-Encoding", "") and not resp.headers.get("Content-Encoding"):
            resp.enable_compression()
    except Exception:  # noqa: BLE001 - sent as it is
        pass
    return resp


# (172.30.32.2, the panel behind HA's login) - other containers on HA's internal network can't reach the panel.
ADDON_FROM = {"172.30.32.1", "172.30.32.2", "127.0.0.1", "::1"}


def guard(password: str | None, addon: bool | None = None, overview: Any = None) -> object:
    addon = bool(os.environ.get("SUPERVISOR_TOKEN")) if addon is None else addon

    @web.middleware
    async def middleware(req: web.Request, handler: object) -> web.StreamResponse:
        if addon and req.remote not in ADDON_FROM:
            return web.Response(status=403, text="Only through Home Assistant")
        if overview is not None and (out := req.headers.get("X-EP-Outside")) and out.startswith("https://") \
                and req.remote in ("172.30.32.1", "127.0.0.1", "::1") and applinks.HEADER not in req.headers \
                and getattr(overview, "outside", None) != out:
            overview.outside = out[:200]  # Home Assistant's address from outside: the phone links (companion)
        if applinks.HEADER in req.headers:
            # A phone link (through the companion): only a link Energy Pilot made, and only what that link may
            link = applinks.find(overview.settings if overview is not None else {}, req.headers.get(applinks.HEADER))
            if link is None:
                return web.Response(status=403, text="This link was deleted")
            if not applinks.allowed(link, req.method, req.path):
                return web.json_response({"error": "view_only"}, status=403)
            req["link"] = link
            if applinks.touch(link):
                overview.save({"app_links": overview.settings.get("app_links")})
        if password and not _auth_ok(req.headers.get("Authorization"), password):
            return web.Response(status=401, headers={"WWW-Authenticate": 'Basic realm="Energy Pilot"'})
        # Changes only as JSON: a web page elsewhere can't send that without the browser asking first (CORS), and it
        # is never allowed - so a page someone in the house opens can't turn control on or change the settings.
        if req.method not in ("GET", "HEAD", "OPTIONS") and req.content_type != "application/json":
            return web.json_response({"error": "json_only"}, status=415)
        return await handler(req)
    return middleware


# Kept by Energy Pilot itself - never written from outside (a page, a script): they steer the hand-back and the sharing
INTERNAL = {"install_id", "hand_back_due", "restore_values", "community", "latest", "trial", "owner_settings", "owner_pending", "owner_last",
            "role_scale_for", "price_scale_for", "telemetry_sent", "first_seen", "first_control", "behind", "app_links"}
# Numbers a setting can sensibly have: an unreadable one is left out (the old value stays), one outside is brought in.
RANGES = {"battery_kwh": (0.5, 2000), "battery_min_soc": (0, 100), "import_limit_kw": (0, 1000), "fuse_a": (1, 400),
          "battery_charge_kw": (0.1, 500), "battery_discharge_kw": (0.1, 500), "charger_kw": (0.5, 400), "ev_car_max_kw": (0.5, 400), "ev_need_kwh": (0, 300), "export_limit_kw": (0, 1000),
          "ev_target": (10, 100), "ev_sun_target": (10, 100), "ev_battery_kwh": (1, 300), "reserve_soc": (0, 100),
          "emergency_soc": (0, 100), "gen_stop_soc": (0, 100), "markup": (-10000, 10000), "sell_bonus_pct": (0, 1000), "sell_bonus_from": (0, 23), "sell_bonus_to": (0, 23), "vat": (0, 100), "sell_price": (-10000, 10000),
          "sell_fee": (-10000, 10000), "battery_wear": (0, 10000), "battery_eff_pct": (50, 100), "battery_price": (0, 10_000_000),
          "tariff_own_price": (0, 10000), "tariff_own_monthly": (0, 1_000_000)}


def clean_settings(body: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for k, v in body.items():
        if k in INTERNAL:
            continue
        if k in RANGES and v is not None and v != "":
            try:
                f = float(str(v).replace(",", "."))
            except ValueError:
                continue
            if f != f or f in (float("inf"), float("-inf")):
                continue
            lo, hi = RANGES[k]
            v = min(hi, max(lo, f))
        out[k] = v
    return out


def cap_export(body: dict[str, Any], settings: dict[str, Any]) -> dict[str, Any]:
    """The export limit never above the grid connection (the import limit - the main fuse, #446): 25 A on three phases
    is about 17 kW, more can't go out either. Also when the import limit is lowered below a limit already set."""
    if "export_limit_kw" not in body and "import_limit_kw" not in body:
        return body
    try:
        grid = float(body.get("import_limit_kw", settings.get("import_limit_kw")) or 0)
        lim = body.get("export_limit_kw", settings.get("export_limit_kw"))
        lim = None if lim in (None, "") else float(str(lim).replace(",", "."))
    except (TypeError, ValueError):
        return body
    if grid > 0 and lim is not None and lim > grid:
        body = {**body, "export_limit_kw": grid}
    return body


def make_app(runner: Runner, overview: Overview, password: str | None = None) -> web.Application:
    app = web.Application(client_max_size=10 * 1024 * 1024, middlewares=[guard(password, overview=overview), _gzip, _static_cache])  # "Get help" may carry a few pictures

    def lang(req: web.Request) -> str:
        code = str(req.query.get("lang", overview.settings.get("language") or overview.ha.config.get("language") or "en"))[:2].lower()
        code = "nb" if code in ("no", "nn") else code
        return code if code in ("da", "en", "de", "fr", "nl", "sv", "nb", "it", "pl") else "en"

    async def get_overview(req: web.Request) -> web.Response:
        from .timing import measure

        with measure("overview_answer"):
            return await _get_overview(req)

    async def _get_overview(req: web.Request) -> web.Response:
        data = overview.snapshot(lang(req))
        st = runner.status()
        data["shadow"] = [{k: a[k] for k in ("name", "mode", "agree", "checks", "errors")} for a in st["apps"]]
        data["connected"] = st["connected"]
        c = overview.controller
        data["in_control"] = [p for p in c.parts() if c.mode(p) == "control"] if c else []  # Energy Pilot's own parts
        data["setup_done"] = bool(overview.settings.get("setup_done"))
        from . import companion

        data["companion"] = companion.status()  # "app": the panel offers the move to HACS (one tap)
        data["companion_snooze"] = overview.settings.get("companion_snooze")
        # the companion set up in Home Assistant (it has entities): the phone links go through it (#309)
        reg = (getattr(overview.controller, "_ent_reg", None) or {}) if overview.controller else {}
        live = any((v or {}).get("platform") == "energy_pilot" for v in reg.values()) or \
            any(k.startswith(("sensor.energipilot", "sensor.energy_pilot")) for k in (getattr(runner.ha, "states", None) or {}))
        data["companion_live"] = live if reg else (live or None)  # (registry not read yet and nothing seen: unknown)
        # the front page asks once whether to share hour by hour (None: not answered yet)
        tel = getattr(overview, "telemetry", None)
        data["share_hours"] = overview.settings.get("share_hours") if tel and tel.on else False
        # sharing with the developer not answered yet (1.57.0): asked once on the front page
        data["share_ask"] = bool(tel and tel.url and tel.asking)
        data["currency"] = runner.ha.config.get("currency") or "EUR"
        from . import away as _away

        data["away"] = _away.state(overview.settings, datetime.now(ZoneInfo(runner.ha.config.get("time_zone") or "UTC")))
        # a power (capacity) tariff set: this month's peak so far on the energy flow card (#320) - only then
        try:
            pt = overview.engine.power_tariff() if overview.engine else None
            data["month_peak"] = {"kw": pt.get("level_kw"), "limit": pt.get("limit_kw")} if pt and pt.get("level_kw") is not None else None
        except Exception:  # noqa: BLE001 - only for the card
            data["month_peak"] = None
        data["price_info"] = overview.price_info
        if overview.engine:
            from datetime import datetime as _dt
            from zoneinfo import ZoneInfo as _Z

            other = None
            if (e := overview.role("battery_cost")) and (stc := runner.ha.states.get(e)):
                try:
                    other = float(stc.get("state"))
                except (TypeError, ValueError):
                    other = None
                # Another system's number only when it's believable: at most three times the dearest price
                # (a glitch once made it 5,208 kr/kWh) - otherwise Energy Pilot's own is shown.
                top = max((h["price"] for h in (data.get("plan") or {}).get("hours", []) if "price" in h), default=5.0)
                if other is not None and not 0 <= other <= 3 * max(top, 1.0):
                    other = None
                # Not when Energy Pilot runs the battery itself (the other system is paused then and its number
                # stands still), nor a 0 while the battery holds power.
                c = overview.controller
                if c and c.mode("battery") == "control":
                    other = None
                if other == 0 and overview.engine.ledger.state.get("stored_kwh", 0) > 0.5:
                    other = None
            data["ledger"] = overview.engine.ledger.summary(_dt.now(_Z(runner.ha.config.get("time_zone") or "UTC")), other)
            # the owner's own plan against Energy Pilot's: only while the battery is in shadow (rival.py)
            data["rival"] = overview.engine.rival.summary(overview.settings.get("rival_from"), overview.settings.get("rival_skip") or ()) if hasattr(overview.engine, "rival") and c and c.mode("battery") == "shadow" else None
            data["ledger"]["view"] = overview.settings.get("saved_view") or "bat"
            data["bill"] = _bill(overview, data["ledger"], _dt.now(_Z(runner.ha.config.get("time_zone") or "UTC")), runner.ha.config.get("country"))
            data["whatif"] = getattr(overview.engine, "whatif", None)
            tf = getattr(overview, "tariffs", None)
            data["tariffs"] = None
            if tf and overview.settings.get("tariff_show", True):
                data["tariffs"] = tf.result
                if not tf.result and (choices := tf.choices()):
                    # Not 7 days of hours yet: the card says so, and the user can already pick their deal.
                    hourly = getattr(overview, "hourly", None)
                    have = len(hourly.days(_dt.now(_Z(runner.ha.config.get("time_zone") or "UTC")).date().isoformat())) if hourly else 0
                    cur = next((c for c in choices if c["id"] == overview.settings.get("tariff_current")), None)
                    data["tariffs"] = {"mode": "collecting", "days": have, "need": 7, "current": cur}
            soc = (overview.flow() or {}).get("soc")
            if soc is not None:
                data["ledger"]["battery_kwh"] = round(soc / 100 * overview.engine.settings().capacity_kwh, 1)
        eng = overview.engine
        if eng and eng.result:
            b = eng.result.get("battery") or {}
            a = eng.agree
            data["engine"] = {"saving": b.get("saving"), "now": b.get("now"), "capacity": b.get("capacity"), "forecast": _forecast(b),
                              "agree": round(100 * a["same"] / a["checks"]) if a["checks"] else None, "checks": a["checks"],
                              "profile": bool(eng.profile), "car": eng.result.get("car"), "cars": eng.result.get("cars"), "things": eng.things.view(overview.settings, datetime.now(eng.tz)), "generator": eng.result.get("generator"), "sources": eng.sources_used(), "learning": eng.learning.summary(), "blend": eng.blend_info(), "retro": eng.retro_shown(),
                              "decision": overview.engine_decision(lang(req)), "selfcheck": _meterless_ask(overview, eng.follow.check()) + eng.checks + (overview.controller.watch_checks() if overview.controller else [])
                              + (overview.curtail.checks() if getattr(overview, "curtail", None) else []),
                              "fixed": _fixed_lines(overview),
                              "can_sell": bool(eng.can_export()), "slot_min": b.get("slot_min"), "temps": eng.battery_temps(),
                              "tested": _tested(overview)}
        if eng:
            data["share_facts"] = _share_facts(eng)
        try:
            from . import trial

            data["trial"] = trial.view(overview, (_tested(overview) or {}).get("result"), datetime.now(ZoneInfo(runner.ha.config.get("time_zone") or "UTC")))
        except Exception:  # noqa: BLE001 - only a hint
            data["trial"] = None
        # What it did today (from the timeline) and what comes next (the plan): the front page's two short lines
        try:
            from . import timeline as _tl

            tz = ZoneInfo(runner.ha.config.get("time_zone") or "UTC")
            tlo = getattr(overview, "timeline", None)
            data["today_log"] = _tl.today(list(tlo.rows) if tlo else [], tz)
            data["next_step"] = _tl.next_step(eng.result if eng else None, overview.sell_sun())
        except Exception:  # noqa: BLE001 - only a hint
            data["today_log"], data["next_step"] = [], None
        try:  # what each car charge and machine run cost (uselog.py)
            data["uses"] = eng.uselog.summary(30, datetime.now(tz)) if eng and getattr(eng, "uselog", None) else None
        except Exception:  # noqa: BLE001 - only a list
            data["uses"] = None
        # For the companion's entities: the battery's health (what it really holds against its label, learned) and
        # whether something needs a look (a warning in the self-check, or Home Assistant not answering)
        try:
            from . import batteries as _bt

            lc, nominal = eng.batt_learn.capacity(), overview.settings.get("battery_kwh")
            if nominal and (more := _bt.extras(overview.settings)):
                # more batteries: the learned capacity is of them all (the plan sees one), so their labels added up (#119)
                nominal = float(nominal) + sum(float(b.get("kwh") or 10) for b in more)
            data["battery_health"] = {"pct": round(100 * float(lc) / float(nominal)), "learned_kwh": round(float(lc), 1),
                                      "nominal_kwh": round(float(nominal), 1)} if lc and nominal else None
        except (AttributeError, TypeError, ValueError, ZeroDivisionError):
            data["battery_health"] = None
        warn = [c.get("key") for c in ((data.get("engine") or {}).get("selfcheck") or []) if c.get("level") in ("warn", "error")]
        data["problem"] = {"on": bool(warn) or not data.get("connected", True), "keys": warn}
        return web.json_response(data)

    def _phase_ctl() -> dict[str, str | None]:
        """Which chargers have their own 1/3-phase choice (so the setting can be shown)."""
        ctl = overview.controller
        if not ctl:
            return {}
        from .adapters import phase_control

        out = {}
        for part in ["car", *getattr(ctl, "car_parts", lambda: [])()]:
            pc = phase_control((getattr(ctl, "entities", None) or {}).get(part) or [], runner.ha.states)
            out[part] = pc["entity"] if pc else None
        return out

    slow: dict[str, tuple[float, int, Any]] = {}

    def once_a_minute(key: str, fn: Any) -> Any:
        """The lists that read every entity in Home Assistant (thousands in a big home): made at most once a minute, and
        again after a setting changed - opening Settings took seconds on a small machine (#216)."""
        now, ver = time.monotonic(), getattr(overview, "_ver", 0)
        hit = slow.get(key)
        if hit and now - hit[0] < 60 and hit[1] == ver:
            return hit[2]
        val = fn()
        slow[key] = (now, ver, val)
        return val

    async def get_settings(_req: web.Request) -> web.Response:
        from .timing import measure

        with measure("settings_answer"):
            return _settings_answer(_req)

    def _settings_answer(_req: web.Request) -> web.Response:
        guess = overview.engine._guess_capacity() if overview.engine else None
        from .sources import ZONES, price_area

        country = (runner.ha.config.get("country") or "DK").upper()
        area = price_area(float(runner.ha.config.get("latitude") or 56), float(runner.ha.config.get("longitude") or 10), country)
        hide = applinks.PRIVATE | INTERNAL if "link" in _req else {"app_links"}
        return web.json_response({"settings": {k: v for k, v in overview.settings.items() if k not in hide},
                                  "link": ({"name": _req["link"].get("name"), "control": bool(_req["link"].get("control"))}
                                           if "link" in _req else None),
                                  "roles": overview.roles(), "capacity_guess": guess, "area_guess": area,
                                  "zones": ZONES.get(country, []), "tou_presets": __import__("energy_pilot.sources", fromlist=["TOU_PRESETS"]).TOU_PRESETS, "country": country, "currency": runner.ha.config.get("currency"), "bare_spot": overview.bare_spot(), "free_best": overview.free_best(), "phase_meters": overview.phase_meters(), "phase_options": once_a_minute("phase_options", lambda: __import__("energy_pilot.phases", fromlist=["options"]).options(runner.ha.states)), "night_update_ok": __import__("energy_pilot.nightupdate", fromlist=["possible"]).possible(),
                                  "sources": {r: overview.source(r) for r in overview.roles()},
                                  # what each sensor in use reads now (#255): a wrong or stuck one is seen at once
                                  "values": _role_values(overview),
                                  # the power tariff found for the house (Norway's steps; Flanders' areas) - offered, never set
                                  "pt_offer": (getattr(overview, "ptsource", None) and overview.ptsource.offer()) or None,
                                  "pt_areas": _pt_areas(overview, country, runner.ha.config.get("latitude"), runner.ha.config.get("longitude")),
                                  "pt_companies": _pt_companies(overview) if country == "SE" else None,
                                  "phones": __import__("energy_pilot.alerts", fromlist=["phones"]).phones(getattr(overview.controller, "services", None)),
                                  "candidates": once_a_minute("candidates", overview.candidates),
                                  "phase_ctl": _phase_ctl(),
                                  "ev_detected": overview.engine.ev_detected if overview.engine else None,
                                  "ev_grid_found": _ev_grid_found(overview),  # does the grid meter see the car? (#437)
                                  "all_sensors": once_a_minute("all_sensors", overview.all_sensors),
                                  "battery_sign_found": overview.engine.sign_found() if overview.engine else None,
                                  "grid_sign_found": overview.grid_sign_found(),
                                  "power_tariff": overview.engine.power_tariff() if overview.engine else None,
                                  "month_peak": overview.engine.month_peak.level() if overview.engine else None,
                                  "capacity_learned": overview.engine.batt_learn.capacity() if overview.engine else None,
                                  "wear_default": overview.engine.wear(own=False) if overview.engine else None,
                                  "market_sell_ok": bool(overview.engine and overview.engine.market_spot()),
                                  "sell_source": overview.engine.sell_source() if overview.engine else None,  # #444
                                  "battery_type_found": overview.engine.battery_type() if overview.engine else None,
                                  "roles_all": {r: overview.role_all(r) for r in ("pv_power", "solar_today", "solar_tomorrow")},
                                  "charger_switches": once_a_minute("switches", switches), "thing_options": once_a_minute("things", thing_options), "charger_devices": once_a_minute("chargers", charger_devices),
                                  "car_plugs": once_a_minute("car_plugs", car_plugs),
                                  "share_on": bool(getattr(overview, "telemetry", None) and overview.telemetry.on),
                                  "car_homes": once_a_minute("car_homes", car_homes),
                                  "sl_catalog": getattr(overview.engine, "sl_catalog", None) if overview.engine else None,
                                  "follow_ok": any(bool((__import__("energy_pilot.adapters", fromlist=["PROFILES"]).PROFILES.get(overview.controller.profile_key(p) or "") or {}).get("follow_start"))
                                                   for p in ("battery", *overview.controller.bat_parts())) if getattr(overview, "controller", None) else False,
                                  # Flanders: the network's kWh price and the excise Energy Pilot fills in (#306) - shown
                                  # with the switch, also while it's off
                                  "be_auto": (lambda s: {"on": bool(__import__("energy_pilot.sources", fromlist=["be_auto"]).be_auto(s)),
                                                         **(__import__("energy_pilot.sources", fromlist=["be_auto"]).be_auto({**s, "be_auto": True}) or {})}
                                              )(overview.settings) if str(runner.ha.config.get("country") or "").upper() == "BE" else None,
                                  "be_catalog": __import__("energy_pilot.vreg", fromlist=["catalog"]).catalog(getattr(overview.engine, "be_deals", None) or {}) if overview.engine and getattr(overview.engine, "be_deals", None) else None,
                                  "be_buy_catalog": __import__("energy_pilot.vreg", fromlist=["catalog"]).catalog(getattr(overview.engine, "be_buy_deals", None) or {}) if overview.engine and getattr(overview.engine, "be_buy_deals", None) else None,
                                  "curtail": overview.curtail.status() if getattr(overview, "curtail", None) else None,
                                  "dk_dso": dk_dso()})

    def dk_dso() -> dict | None:
        """Denmark: the grid company's own tariff Energy Pilot fetched (Energinet's price list, summer and winter by
        date) - shown in the tariff fields, so the old defaults there aren't taken for what is used (#318)."""
        from . import sources

        hours = sources.LIVE_DK.get("dso")
        if str(runner.ha.config.get("country") or "").upper() != "DK" or not hours or len(hours) != 24:
            return None
        gc = getattr(overview, "gridco", None)
        found = (gc.c.get("found") if gc else None) or {}
        gln = overview.settings.get("grid_gln") or ((found.get("best") or {}).get("gln") if found.get("sure") else None)
        name = next((x["name"] for x in (gc.names() if gc else []) if x["gln"] == gln), "") or (found.get("best") or {}).get("name", "")
        return {"name": name, "low": round(hours[3], 3), "high": round(hours[10], 3), "peak": round(hours[18], 3),
                "auto": not overview.settings.get("tariff")}

    def car_homes() -> list:
        """For Settings > Car > Cars: what can say where a car is - its tracker, or a "home" sensor (picked by hand)."""
        from .carhome import options

        return options(getattr(overview.controller, "_ent_reg", None) or {}, runner.ha.states)

    def car_plugs() -> list:
        """For Settings > Car > Cars: the car's own "plugged in" (or charging state) sensors - only from a car's own
        integration (Tesla, VW, Kia …), never the charger's: the charger already tells that a car is in it."""
        import re as _re

        from .chargers import extras
        from .detect import CAR_PLATFORMS, CHARGERS

        reg = getattr(overview.controller, "_ent_reg", None) or {}
        # The car's own integration is also the one its battery level comes from - any brand, known here or not
        # (Lynk & Co wasn't on the list, and its "charger connection status" couldn't be picked).
        socs = {overview.role("ev_soc")} | {c.get("soc") for c in overview.settings.get("cars") or [] if isinstance(c, dict)}
        car_platforms = (set(CAR_PLATFORMS) | {(reg.get(e) or {}).get("platform") for e in socs if e}) - {"ocpp", "evcc_intg", None}
        # (in every language the car's integration names it: Renault's "prise"/"branchement", a German "Stecker" …)
        words = _re.compile(r"plug|cable|kabel|connect|charging_state|charge_state|charger_state|charging_status|ladekabel|stik|"
                            r"prise|branch|stecker|angeschlossen|spina|presa|collegat|laddkabel|kontakt|ansluten|tilkoblet", _re.I)
        chargers_own = {overview.role("ev_plug")} | {c.get("plug") for c in extras(overview.settings)}
        out = []
        for e, s in runner.ha.states.items():
            a = s.get("attributes") or {}
            named = words.search(e) or words.search(str(a.get("friendly_name") or ""))
            plug_class = a.get("device_class") in ("plug", "battery_charging")  # what HA itself calls it, any language
            plat = (reg.get(e) or {}).get("platform")
            # (a car's own cable taken as the charger's plug, when the charger has none - an Emaldo box with a Tesla,
            # #321: it is still that car's, and the car must be able to pick it)
            if not (e.startswith("binary_sensor.") or e.startswith("sensor.")) or (e in chargers_own and plat not in car_platforms) \
                    or not (named or plug_class):
                continue
            if plat in CHARGERS or plat in ("ocpp", "evcc_intg"):
                continue  # the charger already tells that a car is in it
            # A car integration not known here (BMW CarData) or a template of the owner's own (#123): offered too,
            # after the cars' own sensors.
            out.append({"entity_id": e, "name": str(a.get("friendly_name") or e), "car": plat in car_platforms})
        chosen = {c.get("plug") for c in overview.settings.get("cars") or [] if isinstance(c, dict)} - {None, ""}
        for e in chosen - {x["entity_id"] for x in out}:
            if e in runner.ha.states:
                out.append({"entity_id": e, "name": str((runner.ha.states[e].get("attributes") or {}).get("friendly_name") or e), "car": True})
        out.sort(key=lambda x: (not x["car"], not x["entity_id"].startswith("binary_sensor."), x["name"].lower()))
        return [{"entity_id": x["entity_id"], "name": x["name"]} for x in out]

    def charger_devices() -> list:
        """For Settings > Car: the chargers found, each with its power, plug, charged-energy and car-level sensors."""
        from .detect import charger_devices as _cd

        c = overview.controller
        try:
            return _cd(list((getattr(c, "_ent_reg", None) or {}).values()), getattr(c, "_devices", {}) or {}, runner.ha.states)
        except Exception:  # noqa: BLE001 - never in the way of the settings page
            return []

    def thing_options() -> dict:
        """For Settings → Runs cheaply: the switches, start buttons and power sensors that make sense (and all, on request)."""
        from . import things as _things

        c = overview.controller
        used = {e for e in (overview.role(r) for r in ("pv_power", "grid_power", "house_power", "battery_power", "ev_power")) if e}
        return _things.options(getattr(c, "registry", []) or [], getattr(c, "_devices", {}) or {}, runner.ha.states, used)

    def switches() -> dict | None:
        """For Settings → Car → Control: the switches that can start a charger, and what each charger uses now."""
        c = overview.controller
        if not c:
            return None
        parts = ["car", *c.car_parts()]
        return {"options": c.switch_options, "used": {p: c.auto_switch(p) for p in parts},
                "onoff": {p: c.onoff(p) for p in parts},
                # no switch, but the charger's own start and stop buttons (NexBlue Modbus, #318): it is steered by them -
                # "none found" made it look uncontrollable, and an owner built a helper switch for it (#402)
                "buttons": {p: [((c.ha.states.get(e) or {}).get("attributes") or {}).get("friendly_name") or e for e in b]
                            for p in parts if not c.auto_switch(p)
                            and (b := adapters.charger_buttons((getattr(c, "entities", None) or {}).get(p, [])))},
                "native": {p: c.platforms.get(p) in adapters.CHARGER_SERVICES for p in parts},
                # the current control (#233): what can set it, and what each charger uses now (picked or found)
                "current_options": getattr(c, "current_options", None) or [],
                "current_used": {p: c.current_used(p) for p in parts},
                "devices": {p: (getattr(c, "car_device", None) if p == "car" else (getattr(c, "car_devices", None) or {}).get(p)) for p in parts},
                "evcc": c.platforms.get("car") == "evcc_intg",
                "evcc_api": (getattr(overview.engine, "evcc_state", None) is not None) if getattr(overview, "engine", None) else False}

    async def redetect(_req: web.Request) -> web.Response:
        await overview.async_detect()
        return web.json_response({"ok": True})

    async def save_settings(req: web.Request) -> web.Response:
        body = await req.json()
        if isinstance(body.get("_set_number"), dict):  # a check's fix on the inverter itself (its peak shaving)
            n = body.pop("_set_number")
            if str(n.get("entity_id") or "").startswith("number."):
                try:
                    await runner.ha.call_service("number", "set_value", {"entity_id": n["entity_id"], "value": float(n["value"])})
                except Exception:  # noqa: BLE001
                    pass
            if not body:
                if overview.engine:
                    overview.engine.run_soon()  # in the background: the answer isn't held up by the plan (#216)
                return web.json_response({"ok": True})
        # The user's own price or hours after picking a published tariff: theirs from now on - not put back by the
        # next refresh of the published one
        if {"power_tariff_price", "power_tariff_hours", "power_tariff_peaks", "power_tariff_price_off"} & set(body) and "power_tariff_ref" not in body:
            body["power_tariff_ref"] = None
            body.setdefault("power_tariff_checked", None)
        if body.pop("eff_relearn", None) and overview.engine:  # "Measure again": the learned round trip forgotten (#207)
            overview.engine.relearn_efficiency()
            if not body:
                overview.engine.run_soon()
                return web.json_response({"ok": True})
        if "phase_sensors" in body:  # the main fuse's three phases picked (#453): three ids or nothing
            ps = body["phase_sensors"]
            body["phase_sensors"] = [str(e or "") for e in ps][:3] if isinstance(ps, list) and any(ps) else None
        if "cars" in body and not isinstance(body["cars"], list):
            body.pop("cars")  # never wipe the car list with a null (quick taps on the car colours, #225)
        if isinstance(body.get("cars"), list):  # a new car gets its id here
            from .carlist import new_id

            body["cars"] = [{**c, "id": c.get("id") or new_id()} for c in body["cars"] if isinstance(c, dict)]
        c = overview.controller

        def by_register() -> bool:
            # A retry written by register depends on the inverter's map: only that one must never meet the new map.
            # A retry of entity values (Victron's, everyone's on entities) stands on its own - the choice is kept (#86:
            # the choice jumped back to "All" while the old hand-back waited)
            due = (overview.settings.get("hand_back_due") or {}).get("battery") or {}
            return any(x.get("domain") == "solarman" for x in due.get("calls") or [])
        if c and "battery_control_device" in body and by_register():
            return web.json_response({"error": "hand_back_pending"}, status=409)
        if c and "battery_control_device" in body and body["battery_control_device"] != overview.settings.get("battery_control_device") \
                and c.mode("battery") == "control":
            # Another inverter chosen while controlling: the one controlled now is let go first (normal, the owner's
            # settings back), then shadow - control is turned on again for the new one by the owner
            await c.hand_back("battery")
            if by_register():
                return web.json_response({"error": "hand_back_pending"}, status=409)
            c.set_mode("battery", "shadow")
        if c and isinstance(body.get("batteries"), list):
            # An extra battery's inverter picked again (#442): the one controlled now is let go first, then shadow
            from . import batteries as _bats

            was_l, now_l = _bats.extras(overview.settings), _bats.extras({"batteries": body["batteries"]})
            for part, a, b in zip(c.bat_parts(), was_l, now_l):
                if a.get("soc") == b.get("soc") and (a.get("control_device") or None) != (b.get("control_device") or None) \
                        and c.mode(part) == "control":
                    await c.hand_back(part)
                    c.set_mode(part, "shadow")
        if isinstance(body.get("things"), list):
            # A thing removed is a thing said no to: its device isn't offered again (#432, it came back as a suggestion)
            from . import things as _things

            was = body.get("things_dismissed", overview.settings.get("things_dismissed"))
            more = _things.dismissed_after(overview.settings.get("things"), body["things"], getattr(c, "_ent_reg", None) or {}, was)
            if more != list(was or []):
                body["things_dismissed"] = more
        body = cap_export(clean_settings(body), overview.settings)
        ua = req.headers.get("User-Agent") or ""
        overview.save(body, "home_assistant" if "HomeAssistant" in ua or "aiohttp" in ua.lower() else "app")
        # "batteries": a second battery's controls are found at once - else only in the hourly round, and it stayed in
        # shadow, untested, for up to an hour (#176)
        if overview.controller and ("ev_switch" in body or "ev_relay" in body or "ev_current" in body or "chargers" in body or "things" in body or "things_dismissed" in body
                                    or "roles" in body or "battery_control_device" in body or "batteries" in body):
            try:
                await overview.controller.discover()  # the chosen switch - or a charger picked by its sensors - is used at once
            except Exception:  # noqa: BLE001
                pass
        if overview.engine and set(body) & {"tariff", "transfer", "markup", "vat", "price_area", "price_source", "price_mult", "be_buy", "price_fields_vat", "be_auto", "power_tariff_area"}:
            overview.engine._prices_at = 0.0  # the own spot prices are fetched again with the new taxes and area
        if overview.engine and set(body) & {"tariff_own_price", "tariff_own_monthly"}:
            # the own fixed contract (#236): the comparison worked out again now, not in the next 5-minute round
            overview.engine._tariff_task = asyncio.create_task(overview.engine.refresh_tariffs())
        if overview.engine and set(body) - {"saved_view", "grid_gln"}:  # only what the card shows: no new plan
            overview.engine.run_soon()  # in the background: the answer isn't held up by the plan (#216)
        return web.json_response({"ok": True})

    async def things_arm(req: web.Request) -> web.Response:
        """A machine is ready (loaded, door shut): Energy Pilot may start it at the best time - or not after all."""
        body = await req.json()
        if not overview.engine or not body.get("id"):
            return web.json_response({"error": "bad request"}, status=400)
        kind = next((t.get("kind") for t in overview.settings.get("things") or [] if isinstance(t, dict) and t.get("id") == body["id"]), None)
        if body.get("now") and kind == "machine":
            overview.engine.things.start_now(str(body["id"]))  # "Start now" (#226): whatever the price - a person's choice
        else:
            overview.engine.things.arm(str(body["id"]), bool(body.get("armed")), kind)
        if kind == "heatpump" and not body.get("armed"):
            await overview.engine.things.hp_release(runner.ha, str(body["id"]))
        overview.engine.run_soon()  # in the background: the answer isn't held up by the plan (#216)
        return web.json_response({"ok": True})

    async def ev(req: web.Request) -> web.Response:
        """The car buttons: they change the same helpers your dashboard does - a person's choice, so also in shadow."""
        body = await req.json()
        ents = (overview.ev() or {}).get("entities") or {}
        from . import carlist

        car = carlist.car_in(overview.settings, "car")
        if car is not None and not carlist.is_guest(car):  # more cars than chargers: ready, at most, target and trip belong to the car in it
            mine = {}
            if "ready" in body:
                mine["ready"] = str(body.pop("ready"))[:5] or None
            if "cap" in body:
                mine["need_kwh"] = max(0.0, min(200.0, float(body.pop("cap"))))
            if "full" in body:
                mine["need_full"] = bool(body.pop("full"))  # charge until full (carfull.py)
            if "target" in body:
                mine.update(target=max(20, min(100, int(body.pop("target")))), trip=False)
            if "trip" in body:
                mine["trip"] = bool(body.pop("trip"))
            if mine:
                overview.save(carlist.update_car(overview.settings, car["id"], mine))
                if overview.engine:
                    overview.engine.run_soon()  # in the background: the answer isn't held up by the plan (#216)
        if "pause" in body or body.get("manual"):
            # "Stop" while the car charges by plan (#241): no charging - plan or sun - until it is unplugged (or the
            # plan is resumed). "Charge now" ends it too.
            overview.save({"ev_pause": bool(body.get("pause")) and not body.get("manual")})
            if "pause" in body and "manual" not in body:
                if overview.engine:
                    overview.engine.run_soon()  # in the background: the answer isn't held up by the plan (#216)
                if overview.controller:
                    try:
                        if body.get("pause"):
                            overview.controller.stop_pressed("car")  # sent again even when "stop" was already the order (#447)
                        await overview.controller.tick(("car",))
                    except Exception:  # noqa: BLE001 - the next round does it then
                        logging.getLogger("energy_pilot.control").warning("Stop: could not tell the charger at once", exc_info=True)
        if "manual" in body:
            if ents.get("ev_manual"):
                await runner.ha.call_service("input_boolean", "turn_on" if body["manual"] else "turn_off", {"entity_id": ents["ev_manual"]})
            else:
                overview.save({"ev_now": bool(body["manual"])})
            # "Charge now" acts at once - not at the next round (up to 5 minutes later).
            if overview.controller:
                async def _now() -> None:
                    await asyncio.sleep(2 if ents.get("ev_manual") else 0)  # the helper's new state reaches us first
                    try:
                        await overview.controller.tick(("car",))
                    except Exception:  # noqa: BLE001 - the next round does it then
                        logging.getLogger("energy_pilot.control").warning("Charge now: could not tell the charger at once", exc_info=True)
                asyncio.create_task(_now())
        # A helper chosen for it is set; anything else (evcc's plan time, a sensor) can't be - then it is kept here
        if "ready" in body:
            ready = str(body["ready"] or "")[:5] or None
            if str(ents.get("ev_ready") or "").startswith("input_datetime.") and ready:
                await runner.ha.call_service("input_datetime", "set_datetime", {"entity_id": ents["ev_ready"], "time": ready})
            elif ents.get("ev_ready"):
                overview.save({"ev_ready_own": ready})  # a sensor that can't be set (evcc): the time chosen here wins
            else:
                overview.save({"ev_ready": ready})
        if "ready_day" in body:
            # Ready on a later day (#152): the car isn't needed tomorrow - kept until it is unplugged or the day passes
            day = str(body["ready_day"] or "")[:10]
            try:
                ok = day and 0 < (date.fromisoformat(day) - date.today()).days <= 6
            except ValueError:
                ok = False
            overview.save({"ev_ready_day": day if ok else None})
        if "cap" in body:
            try:
                cap = max(0.0, min(200.0, float(str(body["cap"]).replace(",", "."))))
            except (TypeError, ValueError):
                cap = None
            if cap is not None and str(ents.get("ev_cap") or "").startswith("input_number."):
                await runner.ha.call_service("input_number", "set_value", {"entity_id": ents["ev_cap"], "value": cap})
            elif cap is not None:
                overview.save({"ev_need_kwh": cap})
        if "full" in body:  # charge until full - no kWh to guess (carfull.py)
            overview.save({"ev_need_full": bool(body["full"])})
            if overview.engine:
                overview.engine.run_soon()
        if "target" in body:
            overview.save({"ev_target": max(20, min(100, int(body["target"])))})
        if "trip" in body:
            overview.save({"ev_trip": bool(body["trip"])})
        if "sun_target" in body:  # 0/None: the same as the grid target
            v = body["sun_target"]
            overview.save({"ev_sun_target": max(20, min(100, int(v))) if v else None})
        return web.json_response({"ok": True})

    async def charger(req: web.Request) -> web.Response:
        """An extra car's buttons (charger 2, 3 …: "n" is its number): charge now, ready at, at most (kWh), its target
        (%), the next trip and cheapest/solar - from the app, the dashboard card and the companion."""
        from . import chargers as _chargers

        body = await req.json()
        conf = list(overview.settings.get("chargers") or [])
        extras = _chargers.extras(overview.settings)
        try:
            c = extras[int(body["n"]) - 2]
        except (KeyError, ValueError, TypeError, IndexError):
            return web.json_response({"error": "no such car"}, status=400)
        c = dict(c)
        from . import carlist

        car = carlist.car_in(overview.settings, f"car{int(body['n'])}")
        if car is not None and not carlist.is_guest(car):  # the car's own settings go with the car, not the charger (a guest: the charger's)
            mine = {}
            if "ready" in body:
                mine["ready"] = str(body.pop("ready"))[:5] if body.get("ready") else None
            if "cap" in body:
                mine["need_kwh"] = max(0.0, min(200.0, float(body.pop("cap"))))
            if "full" in body:
                mine["need_full"] = bool(body.pop("full"))
            if "target" in body:
                mine.update(target=max(20, min(100, int(body.pop("target")))), trip=False)
            if "trip" in body:
                mine["trip"] = bool(body.pop("trip"))
            if mine:
                overview.save(carlist.update_car(overview.settings, car["id"], mine))
        if "manual" in body:
            c["now"] = bool(body["manual"])
        if "ready" in body:
            c["ready"] = str(body["ready"])[:5] if body["ready"] else None
        if "cap" in body:
            c["need_kwh"] = max(0.0, min(200.0, float(body["cap"])))
        if "full" in body:
            c["need_full"] = bool(body["full"])  # charge until full (carfull.py)
        if "target" in body:
            c["target"] = max(20, min(100, int(body["target"])))
            c["trip"] = False
        if "trip" in body:
            c["trip"] = bool(body["trip"])
        if body.get("mode") in ("cheapest", "solar"):
            c["mode"] = body["mode"]
        conf[conf.index(extras[int(body["n"]) - 2])] = c
        overview.save({"chargers": conf})
        if overview.engine:
            try:
                await overview.engine.run_async()  # "charge now" acts on the new plan just below - in a thread (#216)
            except Exception:  # noqa: BLE001 - the next round plans it then
                pass
        if "manual" in body and overview.controller:  # "charge now" acts at once, not at the next round
            try:
                await overview.controller.tick((f"car{int(body['n'])}",))
            except Exception:  # noqa: BLE001
                logging.getLogger("energy_pilot.control").warning("Charge now: could not tell charger %s at once", body["n"], exc_info=True)
        return web.json_response({"ok": True})

    async def car_in(req: web.Request) -> web.Response:
        """Which car is in a charger, picked by hand ("part": car, car2 …; "car": the car's id or its name). It
        stays for this charge; unplugged, the next car is found by itself again."""
        from . import carlist

        body = await req.json()
        part, want = str(body.get("part") or "car"), str(body.get("car") or "")
        lst = carlist.cars(overview.settings)
        car = next((c for c in lst if c["id"] == want), None) or next((c for c in lst if (c.get("name") or "") == want), None)
        if car is None and lst and want == carlist.GUEST:
            car = {"id": carlist.GUEST}  # a guest (#352): a car not on the list, until it is unplugged
        from .chargers import extras

        parts = ["car"] + [f"car{i + 2}" for i in range(len(extras(overview.settings)))]
        if car is None or part not in parts:
            return web.json_response({"error": "no such car or charger"}, status=400)
        overview.save(carlist.pick(overview.settings, part, car["id"]))
        if overview.engine:
            overview.engine.run_soon()  # in the background (#216)
        return web.json_response({"ok": True})

    page: dict[str, Any] = {}

    async def index(req: web.Request) -> web.StreamResponse:
        """The page (about 1 MB): read and compressed once, sent with an ETag - opening the app again sends only "not
        changed", and the first time about a fifth of it over the line (#216). The same file, the same page."""
        f, sc = FRONTEND / "index.html", FRONTEND / "scenes.js"
        try:
            mt = (f.stat().st_mtime_ns, sc.stat().st_mtime_ns if sc.exists() else 0)
        except OSError:
            return web.FileResponse(f, headers={"Cache-Control": "no-cache"})
        if page.get("mt") != mt:
            import gzip
            import hashlib

            raw = f.read_bytes()
            # The designs' renderer is kept a year by the browser (?v=): its version is its own content, so a new one is
            # fetched the day it changes - a fixed "?v=7" kept phones on the old one for months (1.49.0's clouds)
            if sc.exists():
                raw = raw.replace(b"static/scenes.js?v=7", b"static/scenes.js?v=" + hashlib.sha1(sc.read_bytes()).hexdigest()[:10].encode())
            page.update(mt=mt, raw=raw, gz=gzip.compress(raw, 6), etag='"' + hashlib.sha1(raw).hexdigest()[:20] + '"')
        head = {"Cache-Control": "no-cache", "ETag": page["etag"], "Vary": "Accept-Encoding"}
        if req.headers.get("If-None-Match") == page["etag"]:
            return web.Response(status=304, headers=head)
        if "gzip" in req.headers.get("Accept-Encoding", ""):
            return web.Response(body=page["gz"], content_type="text/html", charset="utf-8", headers={**head, "Content-Encoding": "gzip"})
        return web.Response(body=page["raw"], content_type="text/html", charset="utf-8", headers=head)

    async def status(_req: web.Request) -> web.Response:
        return web.json_response(runner.status())

    async def mode(req: web.Request) -> web.Response:
        body = await req.json()
        if body.get("mode") not in (SHADOW, CONTROL, OFF) or body.get("app") not in runner.apps:
            return web.json_response({"error": "bad request"}, status=400)
        runner.set_mode(body["app"], body["mode"])
        return web.json_response({"ok": True})

    async def stop_all(_req: web.Request) -> web.Response:
        runner.all_to_shadow()
        things = overview.settings.get("things") or []
        if any(isinstance(t, dict) and t.get("kind") == "heatpump" and t.get("live") for t in things):
            overview.save({"things": [{**t, "live": False} if isinstance(t, dict) and t.get("kind") == "heatpump" else t for t in things]})
        if overview.engine:
            await overview.engine.things.hp_release(runner.ha)
        if overview.controller:
            await overview.controller.release()
        if overview.settings.get("trial"):
            overview.save({"trial": None})
        return web.json_response({"ok": True})

    def build_diagnostics() -> dict:
        """What it sees, what it planned and why - no tokens or passwords."""
        import os
        from datetime import datetime as _dt

        eng = overview.engine
        roles = overview.roles()
        ents = {e for v in roles.values() for e in (v if isinstance(v, list) else [v]) if e}
        # charger 2, 3 … and each car's own sensors: what their plug says now (a Tuya charger's status read as "not
        # plugged in" couldn't be seen in the file)
        from . import chargers as _chargers

        for c in list(_chargers.extras(overview.settings)) + [c for c in overview.settings.get("cars") or [] if isinstance(c, dict)]:
            ents |= {c.get(k) for k in ("plug", "power", "session", "switch", "soc") if isinstance(c.get(k), str) and "." in c.get(k)}
        # the battery's own controls (mode selects, limits, switches): what they show and offer (#316)
        ctl = overview.controller
        try:
            chk = ((ctl.status().get("battery") or {}).get("profile") or {}).get("check") or {} if ctl else {}
            ents |= {f.get("entity") for v in chk.values() for f in (v or {}).get("found") or [] if isinstance(f.get("entity"), str)}
        except Exception:  # noqa: BLE001 - diagnostics never fail for this
            pass
        # EDF Tempo: its colour and price sensors too - a plan without the red day can't be read without them (#424)
        if "tempo" in str(roles.get("price") or ""):
            ents |= {e for e in runner.ha.states if e.startswith("sensor.") and "tempo" in e}
        ents = sorted(e for e in ents if e)
        secret =("token", "password", "api_key", "apikey", "secret")
        settings = {k: v for k, v in overview.settings.items() if not any(w in k.lower() for w in secret) and k != "app_links"}
        from .timing import view as _timings

        out = {
            "made": _dt.now().isoformat(timespec="seconds"),
            "version": os.environ.get("BUILD_VERSION", "dev"),
            "timings": _timings(),  # how long the heavy parts take here (#216)
            "ha": {k: runner.ha.config.get(k) for k in ("version", "country", "currency", "time_zone", "unit_system")},
            "settings": settings,
            "roles": roles,
            "states": {e: {"state": (runner.ha.states.get(e) or {}).get("state"),
                           "attributes": {k: v for k, v in ((runner.ha.states.get(e) or {}).get("attributes") or {}).items()
                                          if not any(w in k.lower() for w in secret)}} for e in ents},
            "flow": overview.flow(),
            "plan": overview.plan(),
            "price_info": overview.price_info,
            "engine": None,
            "control": overview.controller.status() if overview.controller else None,
            "curtail": overview.curtail.status() if getattr(overview, "curtail", None) else None,
            # the inverter's own lowest battery levels (Deye's Low/Shutdown/Restart SOC ...): below them it won't discharge
            "inverter_floors": _floors(),
        }
        if eng:
            b = eng.settings()
            out["engine"] = {"battery": {k: (sorted(v) if isinstance(v, frozenset) else v) for k, v in b.__dict__.items()},
                             "result": eng.result, "checks": eng.checks, "learning": eng.learning.summary(),
                             "blend": eng.blend_info(), "sources": eng.sources_used(), "grid_peak_kw": eng.grid_peak.kw(),
                             "sell_prices": {k.isoformat(): v for k, v in sorted(eng.sell_prices().items())},
                             # the battery's own temperature and its cabinet's, and which sensors they come from
                             "battery_temps": {**eng.battery_temps(), "battery_entity": eng.battery_temp_entity(),
                                               "cabinet_entity": overview.role("battery_cabinet_temp")},
                             # the light sensor's model: samples per 10° of the sun, the last estimate (sunpot.py, #221)
                             "sun_potential": eng.sun_pot.info() if overview.role("light_sensor") and getattr(eng, "sun_pot", None) else None}
        return out

    def _floors() -> dict[str, float]:
        from .checks import inverter_floors

        ctl = overview.controller
        ents = (getattr(ctl, "entities", None) or {}).get("battery") or [] if ctl else []
        try:
            return dict(inverter_floors(runner.ha.states, ents, restart=True))
        except Exception:  # noqa: BLE001 - diagnostics never fail for this
            return {}

    async def diagnostics(req: web.Request) -> web.Response:
        """One file to send when something looks wrong."""
        from datetime import datetime as _dt

        out = build_diagnostics()
        name = f"energy_pilot_diagnostics_{_dt.now():%Y%m%d_%H%M}.json"
        return web.json_response(out, dumps=lambda o: __import__("json").dumps(o, default=str, indent=1),
                                 headers={"Content-Disposition": f'attachment; filename="{name}"'})

    async def car_sessions_csv(req: web.Request) -> web.Response:
        """Every car charge and machine run kept, as a CSV file (#183): start, end, kWh, cost, average price, sun, battery, grid."""
        from datetime import datetime as _dt

        u = getattr(overview.engine, "uselog", None) if overview.engine else None
        body = u.csv() if u else "kind;name;start;end;kwh;cost;avg_price;sun_kwh;battery_kwh;grid_kwh\n"
        return web.Response(text=body, content_type="text/csv",
                            headers={"Content-Disposition": f'attachment; filename="energy_pilot_uses_{_dt.now():%Y%m%d}.csv"'})

    async def savings_csv(req: web.Request) -> web.Response:
        """The savings as a CSV file (#337): ?by=day (default, up to two years) or ?by=hour (the last 90 days)."""
        from datetime import datetime as _dt

        by = "hour" if req.query.get("by") == "hour" else "day"
        led = getattr(overview.engine, "ledger", None) if overview.engine else None
        comma = lang(req) != "en"  # a decimal comma where the language writes one, so Excel reads the numbers
        body = led.csv(by, comma) if led else ""
        return web.Response(text=body, content_type="text/csv", charset="utf-8",
                            headers={"Content-Disposition": f'attachment; filename="energy_pilot_savings_{by}_{_dt.now():%Y%m%d}.csv"'})

    async def suggest(req: web.Request) -> web.Response:
        """"Fits your home too" (suggest.js): what HA has, for the shared suggestions - and what was shown or closed."""
        if req.method == "POST":
            b = await req.json() if req.can_read_body else {}
            overview.settings["suggest"] = b.get("value") if isinstance(b.get("value"), dict) else None
            overview.save({})
            return web.json_response({"ok": True})
        ha = runner.ha
        try:
            reg = (await ha.command({"type": "config/entity_registry/list_for_display"})).get("entities", [])
        except Exception:  # noqa: BLE001 - suggestions just get fewer
            reg = []
        keep = {"mobile_app", "zha", "mqtt", "zwave_js", "deconz"}
        cfg = ha.config or {}
        return web.json_response({
            "language": cfg.get("language") or "en",
            "config": {"components": cfg.get("components") or [], "country": cfg.get("country")},
            "states": {e: {"attributes": {k: v for k, v in (st.get("attributes") or {}).items() if k in ("device_class", "friendly_name")}}
                       for e, st in ha.states.items()},
            "entities": {r["ei"]: {"entity_id": r["ei"], "platform": r.get("pl"), "device_id": r.get("di")} for r in reg if r.get("pl") in keep},
            "store": overview.settings.get("suggest"),
        })

    app.router.add_get("/api/suggest", suggest)
    app.router.add_post("/api/suggest", suggest)
    app.router.add_get("/api/diagnostics", diagnostics)
    app.router.add_get("/api/uses.csv", car_sessions_csv)
    app.router.add_get("/api/savings.csv", savings_csv)
    app.router.add_get("/", index)
    app.router.add_get("/api/status", status)
    app.router.add_get("/api/overview", get_overview)
    async def tariff_choices(req: web.Request) -> web.Response:
        """The deals the user may pick as their own (Denmark, UK)."""
        tf = getattr(overview, "tariffs", None)
        return web.json_response({"choices": tf.choices() if tf else [], "current": overview.settings.get("tariff_current")})

    app.router.add_get("/api/tariffs", tariff_choices)
    app.router.add_get("/api/settings", get_settings)
    app.router.add_post("/api/settings", save_settings)
    app.router.add_post("/api/detect", redetect)

    async def entity_info(req: web.Request) -> web.Response:
        """A control's choices for the guide to an own profile: a select's options, a number's range, its value now."""
        out = {}
        for e in str(req.query.get("e", "")).split(",")[:40]:
            s = overview.ha.states.get(e) or {}
            a = s.get("attributes") or {}
            out[e] = {"state": s.get("state"), "options": a.get("options") if isinstance(a.get("options"), list) else None,
                      "min": a.get("min"), "max": a.get("max"), "unit": a.get("unit_of_measurement"),
                      "name": a.get("friendly_name")}
        return web.json_response(out)

    async def control_status(req: web.Request) -> web.Response:
        c = overview.controller
        if c and req.headers.get("X-EP-Guard"):
            c.guard_seen = time.time()  # the integration keeps the way back and sends it, should Energy Pilot stop
        return web.json_response(c.status() if c else {})

    async def control_mode(req: web.Request) -> web.Response:
        body = await req.json()
        c = overview.controller
        if not c or body.get("part") not in c.parts() or body.get("mode") not in ("shadow", "control", "off"):
            return web.json_response({"error": "bad request"}, status=400)
        if body["mode"] != "control":
            await c.hand_back(body["part"])  # leaving control: the inverter back to normal and the owner's settings
        c.set_mode(body["part"], body["mode"])
        if overview.settings.get("trial"):
            overview.save({"trial": None})  # chosen by hand: the trial's own end no longer applies
        await c.tick()
        return web.json_response(c.status())

    async def away_post(req: web.Request) -> web.Response:
        """The "Away" button (away.py): {"on": bool}, {"until": "YYYY-MM-DD"|null}, {"add": {"from", "to"}}, {"remove": from}."""
        from . import away as _away

        body = await req.json() if req.can_read_body else {}
        now = datetime.now(ZoneInfo(runner.ha.config.get("time_zone") or "UTC"))
        try:
            periods = _away.change(overview.settings, body if isinstance(body, dict) else {}, now)
        except ValueError as err:
            return web.json_response({"error": str(err)}, status=400)
        overview.save({"away": periods}, "app")
        if overview.engine:
            overview.engine.run_soon()
        return web.json_response({"ok": True, **_away.state(overview.settings, now)})

    async def charge_to(req: web.Request) -> web.Response:
        """"Charge the battery to X % by HH:MM" (and a date) - from an automation, e.g. before a planned power cut.
        Energy Pilot keeps control and fills it in the cheapest hours before then, once. {"clear": true} drops them."""
        from datetime import UTC, date as _date, time as _time, timedelta as _td

        from .engine import add_once, once_targets

        body = await req.json() if req.can_read_body else {}
        tz = ZoneInfo(runner.ha.config.get("time_zone") or "UTC")
        now = datetime.now(tz)
        if body.get("clear"):
            overview.save({"battery_once": []})
        elif body.get("remove"):  # one of them, by its time (the panel's ✕) - the rest as they are now
            overview.save({"battery_once": [x for x in overview.settings.get("battery_once") or [] if x.get("at") != body["remove"]]})
        else:
            try:
                soc = float(body["soc"])
                hh, mm, *ss = (int(x) for x in str(body["time"]).split(":")[:3])
                day = _date.fromisoformat(str(body["date"])[:10]) if body.get("date") else now.date()
                at = datetime.combine(day, _time(hh, mm, ss[0] if ss else 0), tz)
            except (KeyError, TypeError, ValueError):
                return web.json_response({"error": "soc, time (HH:MM) and maybe date (YYYY-MM-DD)"}, status=400)
            # (compared as moments: the same zone on both sides compares the clock, which repeats when it goes back)
            if not body.get("date") and at.timestamp() <= now.timestamp():
                if at.replace(fold=1).timestamp() > now.timestamp():
                    at = at.replace(fold=1)  # the clock going back: the second 02:30 is still to come
                else:
                    at = datetime.combine(day + _td(days=1), at.time(), tz)  # no date: the next time it is that time
            at = at.astimezone(UTC).astimezone(tz)  # a time the clock skips (spring forward) becomes the real one after
            if not 5 <= soc <= 100 or not now.timestamp() < at.timestamp() <= (now + _td(days=14)).timestamp():
                return web.json_response({"error": "soc 5-100, a time within the next 14 days"}, status=400)
            overview.save({"battery_once": add_once(overview.settings.get("battery_once"), soc, at, now)})
        if overview.engine:
            overview.engine.run_soon()  # in the background (#216)
        s, out = overview.settings, {"ok": True, "targets": [{"at": a.isoformat(), "soc": v} for a, v in once_targets(overview.settings, now)]}
        try:
            grid_ok = overview.engine.settings().grid_charge if overview.engine else True
        except Exception:  # noqa: BLE001
            grid_ok = s.get("grid_charge") is not False
        if not grid_ok:
            out["warning"] = "Charging from the grid is off in Energy Pilot: only the sun can fill the battery"
        return web.json_response(out)

    async def planned_run(req: web.Request) -> web.Response:
        """energy_pilot.planned_run (#228): Home Assistant will start something by itself (a dishwasher at the time
        best_start gave) - shown on the Now page and counted in the plan. Energy Pilot starts nothing.
        {"name", "start", "minutes", "kwh"?} - the same name again replaces it; {"name", "cancel": true} drops it."""
        from . import plannedrun

        body = await req.json() if req.can_read_body else {}
        now = datetime.now(ZoneInfo(runner.ha.config.get("time_zone") or "UTC"))
        eng = overview.engine
        status, out, runs = plannedrun.answer(body, overview.settings.get("planned_runs"), now, overview.settings.get("things"),
                                              eng.things.need if eng and getattr(eng, "things", None) else None)
        if runs is not None:
            overview.save({"planned_runs": runs}, "action")
            if eng:
                eng.run_soon()
        return web.json_response(out, status=status)

    async def trial_post(req: web.Request) -> web.Response:
        """"Try control for 24 hours" / "Not now" / "Keep controlling" / "Stop" / "OK" (trial.py)."""
        from . import trial

        body = await req.json() if req.can_read_body else {}
        act, now = body.get("action"), datetime.now(ZoneInfo(runner.ha.config.get("time_zone") or "UTC"))
        c = overview.controller
        if act == "start":
            ok = trial.start(overview, now)
            if ok and c:
                await c.tick()
            return web.json_response({"ok": ok})
        if act == "stop":
            await trial.end(overview, now)
        elif act == "keep" and c:  # after the trial: control for good
            for p in (overview.settings.get("trial_done") or {}).get("parts") or [p for p in ["battery", *c.bat_parts()] if not c.blocked(p)]:
                c.set_mode(p, "control")
            overview.save({"trial_done_seen": True})
            await c.tick()
        elif act == "no":
            overview.save({"ready_no": __import__("time").time()})
        elif act == "seen":
            overview.save({"trial_done_seen": True})
        return web.json_response({"ok": True})

    async def control_release(_req: web.Request) -> web.Response:
        if overview.controller:
            await overview.controller.release()
        runner.all_to_shadow()
        return web.json_response({"ok": True})

    async def setupcheck_get(_req: web.Request) -> web.Response:
        from . import setupcheck

        try:
            return web.json_response({"checks": setupcheck.run(overview)})
        except Exception:  # noqa: BLE001 - only a check
            logging.getLogger(__name__).debug("Setup check failed", exc_info=True)
            return web.json_response({"checks": []})

    async def selftest_get(_req: web.Request) -> web.Response:
        t = getattr(overview, "selftest", None)
        return web.json_response(t.status() if t else {})

    async def selftest_post(req: web.Request) -> web.Response:
        t = getattr(overview, "selftest", None)
        if not t:
            return web.json_response({"error": "not ready"}, status=503)
        body = await req.json()
        act = body.get("action")
        if act == "start":
            t.start(list(body.get("parts") or ["battery"]))
        elif act == "stop":
            t.stop()
        elif act == "undo":
            t.undo(str(body.get("part")), str(body.get("intent")), str(body.get("entity")))
        elif act == "clear":
            if not t.status()["running"]:
                overview.save({"selftest": {}})
        return web.json_response(t.status())

    async def autofix_post(req: web.Request) -> web.Response:
        a = getattr(overview, "autofix", None)
        body = await req.json()
        key = str(body.get("undo") or "")
        seen = str(body.get("seen") or "")
        if seen and a and not seen.startswith("community|"):  # OK: kept, the line goes away
            a.seen(seen)
        elif key.startswith("community|"):  # a shared fix undone: never used here again
            ign = list(overview.settings.get("community_ignore") or [])
            k = key.split("|", 1)[1]
            overview.save({"community_ignore": ign + [k]})
            if overview.controller:
                overview.controller.__dict__.get("community_used", {}).pop(k, None)
                overview.controller.last.pop("battery", None)
        elif a and key:
            a.undo(key)
        return web.json_response({"fixed": _fixed_lines(overview)})

    async def curtail_test(_req: web.Request) -> web.Response:
        """Settings -> Stop selling at negative prices -> Test (it runs up to 2 minutes; the page asks again)."""
        import asyncio

        cu = getattr(overview, "curtail", None)
        if not cu:
            return web.json_response({"error": "missing"}, status=404)
        if not cu.testing:
            asyncio.create_task(cu.test())
        return web.json_response({"ok": True})

    async def ask_get(_req: web.Request) -> web.Response:
        """Whether the "Ask" box is shown: only with an AI set up in Home Assistant (ask.py)."""
        from . import ask

        ai = ask.agent(runner.ha.states)
        return web.json_response({"available": bool(ai), "by": ai[1] if ai else None})

    async def ask_post(req: web.Request) -> web.Response:
        """A question in your own words, answered by Home Assistant's own AI from what Energy Pilot knows now."""
        from datetime import datetime as _dt
        from zoneinfo import ZoneInfo as _Z

        from . import ask

        body = await req.json() if req.can_read_body else {}
        q = str(body.get("text") or "").strip()
        if not q:
            return web.json_response({"error": "empty"}, status=400)
        lg = str(body.get("lang") or "en")[:2]
        now = _dt.now(_Z(runner.ha.config.get("time_zone") or "UTC"))
        view = overview.snapshot(lg)
        view["currency"] = runner.ha.config.get("currency") or ""
        try:
            view["ledger"] = overview.engine.ledger.summary(now) if overview.engine else {}
        except Exception:  # noqa: BLE001
            view["ledger"] = {}
        try:
            res = await ask.answer(runner.ha, q, view, now, lg)
        except Exception as err:  # noqa: BLE001 - the AI busy or offline: said so
            return web.json_response({"error": "ai_failed", "detail": str(err)[:200]}, status=502)
        return web.json_response(res, status=200 if "answer" in res else 503)

    async def share_profile(req: web.Request) -> web.Response:
        """"Share it": an own profile that passed the self-test goes to the developer as a ready piece of code
        (profileshare.py) - the same way as a report, and only when the user presses it."""
        import aiohttp

        from . import profileshare

        t = getattr(overview, "selftest", None)
        st = t.status() if t else {}
        if not st.get("share") or not REPORT_URL:
            return web.json_response({"error": "not_ready"}, status=400)
        body = await req.json() if req.can_read_body else {}
        c = overview.controller
        custom = overview.settings.get("custom_profile") or {}
        model = str(getattr(c, "model", "") or "") or None
        platform = (getattr(c, "platforms", {}) or {}).get("battery")
        # Only the profile as patterns, the model and the test's own results - no diagnosis, no names, no install id
        diag = {"version": overview.snapshot("en").get("version") or "", "settings": {},
                "ha": {"country": runner.ha.config.get("country")}}
        test = {"results": [{k: r.get(k) for k in ("part", "step", "result")} for r in st.get("results") or []]}
        payload = {"note": profileshare.note(custom, model, platform, str(body.get("lang") or "")[:5], test["results"]),
                   "test": test, "diagnostics": diag, "images": [], "profile": "custom", "lang": str(body.get("lang") or "")[:5]}
        try:
            async with aiohttp.ClientSession() as s:
                async with s.post(REPORT_URL, json=payload, headers={"x-ep-client": "energy-pilot"},
                                  timeout=aiohttp.ClientTimeout(total=60)) as r:
                    res = await r.json(content_type=None)
                    if r.status != 200:
                        return web.json_response({"error": res.get("error") or f"http_{r.status}"}, status=502)
        except Exception as err:  # noqa: BLE001
            return web.json_response({"error": "unreachable", "detail": str(err)[:200]}, status=502)
        overview.save({"profile_shared": profileshare.signature(custom)})
        return web.json_response({"ok": True, "id": res.get("id")})

    async def report(req: web.Request) -> web.Response:
        """'Send to the developer': the test result and the diagnostics go to the report receiver (report-worker/),
        which files them in a private repository - no GitHub account needed. Only when the user presses it."""
        import aiohttp

        url = REPORT_URL
        if not url:
            return web.json_response({"error": "not_configured"}, status=503)
        body = await req.json() if req.can_read_body else {}
        diag = build_diagnostics()
        ctl = diag.get("control") or {}
        for part in ctl.values():  # every control in Home Assistant: long, and names of rooms and people
            if isinstance(part, dict) and isinstance(part.get("profile"), dict):
                part["profile"].pop("all_controls", None)
        t = getattr(overview, "selftest", None)
        test = t.status() if t else {}
        test.pop("report_url", None)
        c = overview.controller
        # Up to 3 pictures (screenshots), already made smaller by the page - kept small here too.
        images = [{"name": str(i.get("name") or "billede")[:60], "data": i["data"]}
                  for i in (body.get("images") or [])[:3]
                  if isinstance(i, dict) and isinstance(i.get("data"), str) and len(i["data"]) <= 2_000_000]
        tl = getattr(overview, "timeline", None)
        diag["timeline"] = tl.last() if tl else []  # the last two days, every 5 minutes: to replay what happened
        payload = {"note": str(body.get("note") or "")[:4000], "test": test, "diagnostics": diag, "images": images,
                   "profile": c.profile_key("battery") if c else None, "lang": str(body.get("lang") or "")[:5],
                   "install": overview.settings.get("install_id")}  # so the answer finds its way back here
        # Written here with default=str (a date or a set in the diagnostics never stops it), and given time: three
        # pictures and the diagnostics over a slow line took longer than a minute, and the send gave up four times
        # (a Danish tester, 2026-12-22). A send that never got an answer is tried once more.
        data = __import__("json").dumps(payload, default=str).encode()
        res, err = None, None
        for _try in range(2):
            try:
                async with aiohttp.ClientSession() as s:
                    async with s.post(url, data=data, headers={"x-ep-client": "energy-pilot", "Content-Type": "application/json"},
                                      timeout=aiohttp.ClientTimeout(total=180, sock_connect=30)) as r:
                        res = await r.json(content_type=None)
                        if r.status != 200:
                            return web.json_response({"error": (res or {}).get("error") or f"http_{r.status}"}, status=502)
                        break
            except Exception as e:  # noqa: BLE001
                err = e
        if res is None:
            return web.json_response({"error": "unreachable", "detail": str(err)[:200]}, status=502)
        notes =dict(overview.settings.get("report_notes") or {})
        if res.get("id") and payload["note"].strip():  # the question is shown above the answers
            notes[str(res["id"])] = payload["note"].strip()
        overview.save({"last_report": {"id": res.get("id"), "t": __import__("time").time()}, "replies": {},
                       "report_notes": dict(list(notes.items())[-10:])})
        return web.json_response({"ok": True, "id": res.get("id")})

    async def report_info(_req: web.Request) -> web.Response:
        return web.json_response({"available": bool(REPORT_URL), "last": overview.settings.get("last_report")})

    async def replies_get(req: web.Request) -> web.Response:
        """Answers to "Get help": the stored ones, fetched fresh when the page asks and they're older than 5 minutes."""
        tel = getattr(overview, "telemetry", None)
        if not tel:
            return web.json_response({})
        got = overview.settings.get("replies") or {}
        if tel.answer_every() and __import__("time").time() - float(got.get("t") or 0) > 300:
            await tel.fetch_answers()
        from . import autoupdate

        auto = await autoupdate.state()
        return web.json_response({**tel.visible(mark_seen=True), "update": tel.update(), "whatsnew": tel.whatsnew(),
                                  "auto_update": None if overview.settings.get("autoupdate_no") else auto})

    async def replies_post(req: web.Request) -> web.Response:
        tel = getattr(overview, "telemetry", None)
        b = await req.json() if req.can_read_body else {}
        if tel and b.get("whatsnew_seen"):  # "OK" on "What's new"
            tel.whatsnew_seen()
            return web.json_response({"ok": True, "whatsnew": None})
        if b.get("auto_update") is True:  # "Update automatically" - Home Assistant's own switch for this app
            from . import autoupdate

            return web.json_response({"ok": await autoupdate.turn_on()})
        if b.get("auto_update") is False:  # "No thanks": the card doesn't come back
            overview.save({"autoupdate_no": True})
            return web.json_response({"ok": True})
        if tel and b.get("snooze"):  # "Later" on the update card: hidden for 7 days
            tel.snooze()
            return web.json_response({"ok": True, "update": tel.update()})
        if tel and b.get("hide"):  # "Close" on an answer - it comes back with a new comment
            tel.hide(str(b["hide"]))
            return web.json_response({"ok": True, "replies": tel.visible()})
        images = [{"name": str(i.get("name") or "picture")[:60], "data": i["data"]}
                  for i in (b.get("images") or [])[:3]
                  if isinstance(i, dict) and isinstance(i.get("data"), str) and len(i["data"]) <= 2_000_000]
        if not tel or not (str(b.get("text") or "").strip() or images):
            return web.json_response({"ok": False, "error": "content"}, status=400)
        res = await tel.write_back(b.get("id"), b.get("text"), images)
        return web.json_response({**res, "replies": tel.visible()}, status=200 if res.get("ok") else 502)

    app.router.add_post("/api/report", report)
    app.router.add_post("/api/share_profile", share_profile)
    app.router.add_get("/api/ask", ask_get)
    app.router.add_post("/api/ask", ask_post)
    app.router.add_post("/api/curtail_test", curtail_test)
    app.router.add_get("/api/replies", replies_get)
    app.router.add_post("/api/replies", replies_post)
    app.router.add_get("/api/report", report_info)
    app.router.add_post("/api/autofix", autofix_post)
    app.router.add_get("/api/selftest", selftest_get)
    app.router.add_get("/api/setupcheck", setupcheck_get)
    app.router.add_post("/api/selftest", selftest_post)
    app.router.add_get("/api/control", control_status)
    app.router.add_get("/api/entity_info", entity_info)
    app.router.add_post("/api/control", control_mode)
    app.router.add_post("/api/charge_to", charge_to)
    app.router.add_post("/api/planned_run", planned_run)
    app.router.add_post("/api/away", away_post)
    app.router.add_post("/api/control/release", control_release)
    app.router.add_post("/api/trial", trial_post)
    app.router.add_post("/api/ev", ev)
    app.router.add_post("/api/charger", charger)
    app.router.add_post("/api/car_in", car_in)
    app.router.add_post("/api/things/arm", things_arm)
    app.router.add_post("/api/mode", mode)
    app.router.add_post("/api/shadow_all", stop_all)
    async def links_get(_req: web.Request) -> web.Response:
        return web.json_response({"links": applinks.shown(overview.settings, getattr(overview, "outside", None)),
                                  "outside": bool(getattr(overview, "outside", None))})

    async def links_post(req: web.Request) -> web.Response:
        """New link {name, control}, or {delete: id} - from Home Assistant's own page only (a link can't reach this)."""
        b = await req.json()
        cur = applinks.links(overview.settings)
        if b.get("delete"):
            cur = [x for x in cur if x.get("id") != b["delete"]]
        elif len(cur) < applinks.MAX:
            cur.append(applinks.make(str(b.get("name") or ""), bool(b.get("control"))))
        overview.save({"app_links": cur})
        return await links_get(req)

    async def manifest(_req: web.Request) -> web.Response:
        """The phone's home screen icon: opens on its own, without the browser's bar."""
        return web.json_response({"name": "Energy Pilot", "short_name": "Energy Pilot", "start_url": "./", "scope": "./",
                                  "display": "standalone", "background_color": "#06080d", "theme_color": "#06080d",
                                  "icons": [{"src": "static/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
                                            {"src": "static/icons/icon-512.png", "sizes": "512x512", "type": "image/png"}]},
                                 content_type="application/manifest+json")

    app.router.add_get("/api/app_links", links_get)
    app.router.add_post("/api/app_links", links_post)
    async def sw(_req: web.Request) -> web.Response:
        """A service worker that does nothing but be there: some browsers offer "Install" only with one."""
        return web.Response(text="self.addEventListener('fetch', () => {});\n", content_type="application/javascript",
                            headers={"Cache-Control": "no-cache"})

    app.router.add_get("/manifest.webmanifest", manifest)
    app.router.add_get("/sw.js", sw)
    app.router.add_static("/static", FRONTEND)
    return app
