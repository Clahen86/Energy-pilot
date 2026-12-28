"""Learning together: anonymous lines that make Energy Pilot better for everyone - only after the user said yes to
the question (a new installation sends nothing before; one from before 1.57.0 that never answered goes on as it did
until it answers). Off in Settings at any time. README "Privacy" says the same for users.

With this installation's random id (install_id - links one installation's lines, nothing else). Sent:
- once a day: version, Home Assistant version, country, language, which profile/charger/price source and battery
  integration, what the house has (battery, car, solar …), Shadow/Control per part, days in shadow before control,
  saved this month (rounded), battery size (rounded), how well yesterday's forecasts hit, which features are on, and
  what it learned: the battery's round trip, capacity and type, the sun's bias, reaction times, the car's make, model
  and learned battery size (never its name). How it is set up (setupinfo.py): the inverter's and charger's maker,
  model, integration, profile and the entities used - ids with the user's own names (device, people, rooms, floors,
  zones, home) taken out, their unit, range and options - and what failed.
- after a self-test: the result per step, and what it mended (the option names the inverter itself offers).
- when something was mended by itself: only which kind (fuse, kW, price …).
- when the app itself fails: the kind of error and where in the code - once a day per error.
- only with the separate "share hour by hour" yes: yesterday hour by hour and a ~10 km area (hours_on).

Answers from the developer: with sharing on, for 60 days after a "Get help" report or an app error was sent, the
developer's comments on it are fetched with the install_id and shown in the app (Settings); a new one also gives a
notification in Home Assistant - once per comment. With sharing off: only while a report the user sent is open, and at
most 14 days after the last report or answer.

Fetched once a day whatever the setting (downloads only, nothing of the home sent): fixes that 3 installations with the
same profile found (control._fixed), how many have tested each profile, and the shared house model (sharedmodel.py).
"""

from __future__ import annotations

import asyncio
from datetime import date
import hashlib
import logging
import os
import time
import traceback
from typing import Any
import uuid

_LOGGER = logging.getLogger(__name__)
DAY_S = 24 * 3600
REPLY_DAYS = 60
REPLY_DAYS_OFF = 14  # sharing off: answers to a report the user sent, at most this long after the last word
FRESH_S = 7 * DAY_S  # asked every 10 minutes the first week after a report or an error, then hourly
CLOSED_KEEP_S = 7 * DAY_S  # an answer on a closed issue goes away a week after it was closed
SEEN_KEEP_S = 14 * DAY_S  # ... or two weeks after it was seen - a new comment brings it back
NEW_ANSWER = {
    "da": "💬 Ny besked fra udvikleren. Åbn Energipilot → Indstillinger for at læse den.",
    "en": "💬 New message from the developer. Open Energy Pilot → Settings to read it.",
    "de": "💬 Neue Nachricht vom Entwickler. Öffne Energy Pilot → Einstellungen, um sie zu lesen.",
    "fr": "💬 Nouveau message du développeur. Ouvrez Energy Pilot → Réglages pour le lire.",
    "nl": "💬 Nieuw bericht van de ontwikkelaar. Open Energy Pilot → Instellingen om het te lezen.",
    "sv": "💬 Nytt meddelande från utvecklaren. Öppna Energy Pilot → Inställningar för att läsa det.",
    "nb": "💬 Ny melding fra utvikleren. Åpne Energy Pilot → Innstillinger for å lese den.",
    "it": "💬 Nuovo messaggio dallo sviluppatore. Apri Energy Pilot → Impostazioni per leggerlo.",
    "pl": "💬 Nowa wiadomość od dewelopera. Otwórz Energy Pilot → Ustawienia, aby ją przeczytać.",
}


def _r(v: Any, step: float = 1.0) -> float | None:
    try:
        return round(round(float(v) / step) * step, 1)
    except (TypeError, ValueError):
        return None


class Telemetry:
    def __init__(self, overview: Any, url: str) -> None:
        self.ov, self.url = overview, url.rstrip("/") if url else ""
        self._errors_sent: dict[str, str] = {}
        if not self.ov.settings.get("install_id"):
            # a new installation: nothing goes to the developer until the user has answered the question (1.57.0)
            self.ov.save({"install_id": uuid.uuid4().hex, "first_seen": date.today().isoformat(), "share_new": True})

    @property
    def on(self) -> bool:
        """Sharing with the developer. share_anonymous True/False is the user's own answer (the question, or Settings).
        Not answered yet: a new installation (1.57.0+) shares nothing; an older one goes on as it did until it answers."""
        if not self.url:
            return False
        v = self.ov.settings.get("share_anonymous")
        if v is None:
            return not self.ov.settings.get("share_new")
        return v is not False

    @property
    def asking(self) -> bool:
        """The question is still to be answered (shown once: the setup's end, or a card on the front page)."""
        return self.ov.settings.get("share_anonymous") is None

    @property
    def hours_on(self) -> bool:
        """Yesterday hour by hour and the ~10 km area (the sky network, neighbours' grid tariff): only when the user
        has said yes to it themselves (the card on the front page, or Settings) - it tells when someone is home."""
        return self.on and self.ov.settings.get("share_hours") is True

    # ---------- sending ----------
    async def _post(self, kind: str, payload: dict[str, Any]) -> bool:
        if not self.on:
            return False
        import aiohttp

        body = {"kind": kind, "install": self.ov.settings.get("install_id"), **payload}
        try:
            async with aiohttp.ClientSession() as s:
                async with s.post(f"{self.url}/t", json=body, headers={"x-ep-client": "energy-pilot"},
                                  timeout=aiohttp.ClientTimeout(total=20)) as r:
                    return r.status == 200
        except Exception:  # noqa: BLE001 - never in the way
            return False

    def event(self, kind: str, payload: dict[str, Any]) -> None:
        """Send in the background - never waits, never fails anything."""
        if not self.on:
            return
        try:
            asyncio.get_running_loop().create_task(self._post(kind, payload))
        except RuntimeError:
            pass

    # ---------- what is sent ----------
    def daily(self) -> dict[str, Any]:
        from . import mlcheck

        o, s = self.ov, self.ov.settings
        c = getattr(o, "controller", None)
        eng = getattr(o, "engine", None)
        f = o.flow() if hasattr(o, "flow") else {}
        modes = {p: c.mode(p) for p in c.parts()} if c else {}
        if any(m == "control" for m in modes.values()) and not s.get("first_control"):
            o.save({"first_control": date.today().isoformat()})
        try:
            days = (date.fromisoformat(s["first_control"]) - date.fromisoformat(s["first_seen"])).days if s.get("first_control") and s.get("first_seen") else None
        except ValueError:
            days = None
        src = str(o.source("price") or "") if hasattr(o, "source") else ""
        price = src.split(":", 1)[1] if src.startswith("integration:") else ("own" if eng and getattr(eng, "own_prices", None) and not o.role("price") else src or None)
        ledger, y, cap = {}, {}, None
        if eng:
            try:
                from datetime import datetime
                from zoneinfo import ZoneInfo

                ledger = eng.ledger.summary(datetime.now(ZoneInfo(o.ha.config.get("time_zone") or "UTC")))
                y = (eng.learning.summary() or {}).get("yesterday") or {}
                cap = eng.settings().capacity_kwh
            except Exception:  # noqa: BLE001
                pass
        has = (f.get("has") or {}) if isinstance(f, dict) else {}
        # No battery profile: which integration the battery's level comes from (e.g. "sunsynk") - only that name,
        # so the developer can see which inverters are worth a profile.
        bat_int = None
        if c and not c.profile_key("battery") and (soc := o.role("battery_soc") if hasattr(o, "role") else None):
            bat_int = next((e.get("platform") for e in getattr(c, "registry", None) or [] if e.get("entity_id") == soc), None)
        out = {
            "version": os.environ.get("BUILD_VERSION", "dev"), "ha": str(o.ha.config.get("version") or "")[:12],
            "country": o.ha.config.get("country"), "currency": o.ha.config.get("currency"),
            "lang": s.get("language") or o.ha.config.get("language"),
            "profile": c.profile_key("battery") if c else None, "model": getattr(c, "model", None) if c else None,
            "charger": (c.platforms.get("car") if c else None), "price": price,
            "has": {"battery": bool(has.get("battery")), "car": bool(has.get("ev")), "pv": bool(has.get("pv")),
                    "things": bool(s.get("things")), "batteries": bool(s.get("batteries"))},
            "modes": modes, "days_to_control": days,
            "saved_month": _r(ledger.get("month"), 0.5), "battery_kwh": _r(cap, 0.5),
            "sun_err": _r(y.get("sun_err_ml") or y.get("sun_err_simple"), 0.01), "house_err": _r(y.get("house_err_ml") or y.get("house_error"), 0.01),
            "sun_source": getattr(o, "sun_source", None), "ml": mlcheck.why() or "ok",
            "features": {"export": bool(s.get("battery_export")), "targets": bool(s.get("battery_targets")), "things": bool(s.get("things")),
                         "power_tariff": bool(s.get("power_tariff_price")), "offgrid": bool(s.get("offgrid"))},
        }
        if bat_int:
            out["battery_integration"] = str(bat_int)[:40]
        if eng:  # what it has learned itself, for the shared knowledge (common.py) - two ratios, rounded
            try:
                ls = eng.learning.state
                learned: dict[str, Any] = {"days": len(ls.get("reports") or []),
                                           "sun": {k: round(float(v), 2) for k, v in (ls.get("solar_bias") or {}).items() if k in ("cloudy", "clear")}}
                m = eng.batt_learn._medians()
                if m and m[2] >= 5:
                    learned["eff"] = round(min(0.95, max(0.7, m[1] / m[0])), 2)
                    learned["battery_type"] = eng.battery_type()["type"]
                if (ac := getattr(eng, "ac_steps", None)) is not None:  # the round trip measured on the grid (acsteps.py)
                    ai = ac.info(m)
                    if ai["in"] or ai["out"]:
                        learned["ac"] = {k: v for k, v in ai.items() if k != "need"}
                        if m:
                            learned["ac"]["raw"] = round(m[1] / m[0], 3)  # what the battery's own numbers say, uncapped
                if (cy := getattr(eng, "cycles", None)) is not None:  # whole-point round trip and its self-checks (cycles.py)
                    ce = cy.estimate()
                    if ce["points"]:
                        learned["cyc"] = {k: ce.get(k) for k in ("rt", "raw", "points", "days", "spread", "old", "new", "other", "check")}
                if (lc := eng.batt_learn.capacity()) and s.get("battery_kwh"):  # the battery's health (common.py)
                    learned["cap"], learned["nominal"] = round(float(lc), 1), round(float(s["battery_kwh"]), 1)
                tf, home = s.get("tariff"), eng.home()
                if isinstance(tf, dict) and home and all(isinstance(tf.get(k), (int, float)) for k in ("low", "high", "peak")):
                    from . import skynet

                    # the grid tariff the user typed in, for neighbours with the same grid company (public prices)
                    if self.hours_on:  # the area only with the user's yes
                        learned["tariff"] = {k: round(float(tf[k]), 3) for k in ("low", "high", "peak")}
                        learned["cell"] = skynet.cell(*home)
                if tp := eng.batt_learn.taper():
                    learned["taper"] = [[float(lvl), float(sh)] for lvl, sh in tp]
                from . import react

                if rc := react.mine(ls):  # how long the inverter and the charger take to react (react.py)
                    learned["react"] = rc
                # the car's battery size as learned here, with its make and model (never its name) - one car only
                from . import carlist

                if c and carlist.car_in(s, "car") is None and hasattr(eng, "car_size") and (cm := c.car_model()):
                    kwh, src = eng.car_size.kwh(s)
                    if src == "learned":
                        learned["car"] = {"model": cm, "kwh": round(float(kwh), 1)}
                t = ls.get("tune") or {}
                if eng.learning.tuned() and int(t.get("days") or 0) >= 5 and isinstance(t.get("f"), (int, float)):
                    learned["tune"] = {"f": round(float(t["f"]), 2), "m": round(float(t.get("m") or 0), 2)}  # tested on its own days
                out["learned"] = learned
            except Exception:  # noqa: BLE001
                pass
        return out

    def test_result(self, results: list[dict[str, Any]]) -> None:
        c = getattr(self.ov, "controller", None)
        keep = ("part", "step", "result", "why", "option_from", "option_to", "offline", "secs", "sent", "ncalls", "nmiss")
        self.event("test", {"profile": c.profile_key("battery") if c else None, "model": getattr(c, "model", None) if c else None,
                            "version": os.environ.get("BUILD_VERSION", "dev"),
                            "charger": (c.platforms.get("car") or self._switch_kind()) if c else None,
                            "results": [{k: r.get(k) for k in keep if r.get(k) is not None} for r in results]})

    def _switch_kind(self) -> str | None:
        """A charger run by a plain switch (no charger integration): "switch:<its integration>" - so the shared car
        tests aren't all "null" (27 of 30 were)."""
        e = (self.ov.settings or {}).get("ev_switch")
        if not e:
            return None
        reg = getattr(getattr(self.ov, "controller", None), "_ent_reg", None) or {}
        return f"switch:{(reg.get(e) or {}).get('platform') or '?'}"[:60]

    def mended(self, key: str, what: str) -> None:
        self.event("autofix", {"key": f"{what}:{key.split(':', 1)[-1]}" if ":" in key else what})

    def error(self, record: logging.LogRecord) -> None:
        """The kind of error and where in Energy Pilot's own code - no message (it may hold entity names)."""
        if not record.exc_info or not record.exc_info[1]:
            return
        exc = record.exc_info[1]
        if _network(exc):
            return
        frames = [fr for fr in traceback.extract_tb(record.exc_info[2]) if "energy_pilot" in fr.filename]
        where = f"{os.path.basename(frames[-1].filename)}:{frames[-1].lineno} {frames[-1].name}" if frames else "?"
        text = f"{type(exc).__name__} at {where} ({record.name})"
        if getattr(exc, "kind", None) and getattr(exc, "code", None):
            text += f" [{exc.kind} {exc.code}]"  # Home Assistant's refusal: the command and its error code
        h = hashlib.sha1(text.encode()).hexdigest()[:16]
        today = date.today().isoformat()
        if self._errors_sent.get(h) == today:
            return
        self._errors_sent[h] = today
        if self.on:
            self.ov.save({"last_error": time.time()})  # a note from the developer may come back (fetch_answers)
        self.event("error", {"hash": h, "text": text, "version": os.environ.get("BUILD_VERSION", "dev")})

    # ---------- answers to "Get help" ----------
    async def _ask(self, path: str, body: dict[str, Any]) -> dict[str, Any] | None:
        import aiohttp

        try:
            async with aiohttp.ClientSession() as s:
                async with s.post(f"{self.url}{path}", json={"install": self.ov.settings.get("install_id"), **body},
                                  headers={"x-ep-client": "energy-pilot"}, timeout=aiohttp.ClientTimeout(total=30)) as r:
                    d = await r.json(content_type=None)
                    return d if r.status == 200 else {"error": d.get("error") or f"http_{r.status}"}
        except Exception:  # noqa: BLE001
            return None

    def _last_sent(self) -> float:
        return max(float((self.ov.settings.get("last_report") or {}).get("t") or 0), float(self.ov.settings.get("last_error") or 0))

    def wants_answers(self) -> bool:
        if not self.url:
            return False
        if self.on:
            return time.time() - self._last_sent() < REPLY_DAYS * DAY_S
        return self._report_open()

    def _report_open(self) -> bool:
        """Sharing off: answers are fetched only for a "Get help" report the user sent themselves - while it is open,
        and at most 14 days after the last report or answer. Never otherwise."""
        from datetime import datetime

        sent = float((self.ov.settings.get("last_report") or {}).get("t") or 0)
        if not sent:
            return False
        got = self.ov.settings.get("replies") or {}
        last = sent
        for r in got.get("reports") or []:
            for m in r.get("msgs") or []:
                try:
                    last = max(last, datetime.fromisoformat(str(m.get("t")).replace("Z", "+00:00")).timestamp())
                except (TypeError, ValueError):
                    pass
        if time.time() - last >= REPLY_DAYS_OFF * DAY_S:
            return False
        reports = got.get("reports")
        if not reports:
            return True  # just sent: not listed yet
        return any(r.get("state") != "closed" and not r.get("closed_at") for r in reports)

    def answer_every(self) -> float | None:
        if self.wants_answers():
            return 600 if time.time() - self._last_sent() < FRESH_S else 3600
        return DAY_S if self.on else None  # an error sent by an older version

    @staticmethod
    def _key(r: dict[str, Any]) -> str:
        return str(r.get("id") or "e:" + hashlib.sha1(str(r.get("error")).encode()).hexdigest()[:12])

    @staticmethod
    def _newest(r: dict[str, Any]) -> str:
        return max((str(m.get("t") or "") for m in r.get("msgs") or [] if m.get("from") == "dev"), default="")

    def visible(self, mark_seen: bool = False) -> dict[str, Any]:
        """What the page shows: not the ones closed with "Close", a closed issue after a week, or one seen two weeks ago."""
        from datetime import datetime

        got = self.ov.settings.get("replies") or {}
        hidden = dict(self.ov.settings.get("replies_hidden") or {})
        shown = dict(self.ov.settings.get("replies_shown") or {})
        now, out, changed = time.time(), {"reports": [], "notes": [], "t": got.get("t")}, False
        for kind in ("reports", "notes"):
            for r in got.get(kind) or []:
                k, new = self._key(r), self._newest(r)
                if k in hidden and hidden[k] >= new:
                    continue
                closed = r.get("closed_at")
                try:
                    if closed and datetime.fromisoformat(str(closed).replace("Z", "+00:00")).timestamp() < now - CLOSED_KEEP_S and new <= closed:
                        continue
                except ValueError:
                    pass
                sh = shown.get(k)
                if new and sh and sh.get("t") == new and now - float(sh.get("at") or 0) > SEEN_KEEP_S:
                    continue
                if mark_seen and new and (not sh or sh.get("t") != new):
                    shown[k], changed = {"t": new, "at": now}, True
                if kind == "reports" and not r.get("question"):  # what the user asked, kept here when it was sent
                    r = {**r, "question": (self.ov.settings.get("report_notes") or {}).get(str(r.get("id"))) or None}
                out[kind].append({**r, "key": k})
        if changed:
            keep = {self._key(r) for kind in ("reports", "notes") for r in got.get(kind) or []}
            self.ov.save({"replies_shown": {k: v for k, v in shown.items() if k in keep}})
        return out

    def hide(self, key: str) -> None:
        got = self.ov.settings.get("replies") or {}
        r = next((x for kind in ("reports", "notes") for x in got.get(kind) or [] if self._key(x) == key), None)
        if r is not None:
            self.ov.save({"replies_hidden": {**(self.ov.settings.get("replies_hidden") or {}), key: self._newest(r)}})

    # ---------- updates (the same rules as in the other apps) ----------
    @staticmethod
    def _ver(v: Any) -> tuple[int, ...]:
        import re

        return tuple(int(x) for x in re.findall(r"\d+", str(v or ""))[:3]) or (0,)

    def _fixed(self) -> list[dict[str, str]]:
        """Errors this installation had that are fixed in a newer version than it runs ("Fixed in x.y.z")."""
        import re

        cur, out = self._ver(os.environ.get("BUILD_VERSION", "dev")), []
        for n in (self.ov.settings.get("replies") or {}).get("notes") or []:
            for m in n.get("msgs") or []:
                hit = re.search(r"fixed in v?(\d+\.\d+(?:\.\d+)?)", str(m.get("text") or ""), re.I)
                if hit and self._ver(hit.group(1)) > cur:
                    out.append({"error": str(n.get("error") or "")[:120], "version": hit.group(1), "key": str(n.get("hash") or n.get("error"))[:60]})
                    break
        return out

    def update(self) -> dict[str, Any] | None:
        """The update card: small fixes once 7 days behind, new features after 2 days, at once when an error it had is fixed."""
        from datetime import datetime

        lt, cur = self.ov.settings.get("latest") or {}, os.environ.get("BUILD_VERSION", "dev")
        lv, fixed = str(lt.get("version") or ""), self._fixed()
        if not lv or cur == "dev" or self._ver(lv) <= self._ver(cur):
            return None
        now, since = time.time(), dict(self.ov.settings.get("behind") or {})
        if lv not in since:
            try:
                since[lv] = datetime.fromisoformat(str(lt.get("date"))).timestamp() if lt.get("date") else now
            except ValueError:
                since[lv] = now
            self.ov.save({"behind": {lv: since[lv]}})
        big = self._ver(lv)[:2] > self._ver(cur)[:2]
        sn = self.ov.settings.get("update_snooze") or {}
        snoozed = now < float(sn.get("until") or 0) and not (big and self._ver(lv)[:2] > self._ver(sn.get("version"))[:2])
        due = bool(fixed) or (now - float(since[lv]) >= (2 if big else 7) * DAY_S and not snoozed)
        from . import changelog

        changes = changelog.between(changelog.parse(str(self.ov.settings.get("changelog_remote") or "")), cur, lv)
        return {"version": lv, "current": cur, "note": str(lt.get("note") or ""), "important": bool(lt.get("important")),
                "repo": str(lt.get("repo") or ""), "big": big, "fixed": fixed, "due": due, "changes": changes}

    def whatsnew(self) -> dict[str, Any] | None:
        """After an update: what changed since the version that was here before - once, until "OK"."""
        from . import changelog

        cur = os.environ.get("BUILD_VERSION", "dev")
        if cur == "dev":
            return None
        seen = str(self.ov.settings.get("whatsnew_seen") or "")
        if not seen:
            self.ov.save({"whatsnew_seen": cur})  # a new install: nothing is new to them
            return None
        if self._ver(seen) >= self._ver(cur):
            return None
        changes = changelog.between(changelog.local(), seen, cur)
        if not changes:
            self.ov.save({"whatsnew_seen": cur})
            return None
        return {"from": seen, "to": cur, "changes": changes}

    def whatsnew_seen(self) -> None:
        self.ov.save({"whatsnew_seen": os.environ.get("BUILD_VERSION", "dev")})

    async def fetch_changelog(self) -> None:
        """The newest CHANGELOG.md from GitHub, when a newer version is out - so the update card lists what it brings."""
        import aiohttp

        from . import changelog

        lt, cur = self.ov.settings.get("latest") or {}, os.environ.get("BUILD_VERSION", "dev")
        lv = str(lt.get("version") or "")
        if not lv or cur == "dev" or self._ver(lv) <= self._ver(cur) or self.ov.settings.get("changelog_for") == lv:
            return
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get(changelog.REMOTE, timeout=aiohttp.ClientTimeout(total=20)) as r:
                    if r.status != 200:
                        return
                    text = await r.text()
        except Exception:  # noqa: BLE001
            return
        keep = changelog.between(changelog.parse(text), cur, lv, most=12, items=8)
        self.ov.save({"changelog_for": lv, "changelog_remote": "\n".join(
            [f"## {c['version']} – {c['date']}\n" + "\n".join(f"- {i}" for i in c["items"]) for c in keep])})

    async def _update_notices(self) -> None:
        """A notification in Home Assistant (never on the phone): an error it had is fixed, or 30 days behind something important."""
        u = self.update()
        if not u:
            return
        da = str(self.ov.settings.get("language") or self.ov.ha.config.get("language") or "en")[:2] == "da"
        told, msgs = dict(self.ov.settings.get("update_told") or {}), []
        for f in u["fixed"]:
            if told.get("fixed:" + f["key"]) != f["version"]:
                told["fixed:" + f["key"]] = f["version"]
                msgs.append(("energy_pilot_fixed", f"✅ Fejlen, du havde i Energipilot, er rettet i version {f['version']}. Opdater i add-on-butikken." if da
                             else f"✅ The error you had in Energy Pilot is fixed in version {f['version']}. Update in the add-on store."))
        if u["important"] and time.time() - float((self.ov.settings.get("behind") or {}).get(u["version"]) or time.time()) >= 30 * DAY_S and told.get("important") != u["version"]:
            told["important"] = u["version"]
            msgs.append(("energy_pilot_update", f"⬆️ Energipilot {u['version']} har en vigtig rettelse. Opdater i add-on-butikken." if da
                         else f"⬆️ Energy Pilot {u['version']} has an important fix. Update in the add-on store."))
        if msgs:
            self.ov.save({"update_told": told})
        for nid, text in msgs:
            try:
                await self.ov.ha.call_service("persistent_notification", "create", {"notification_id": nid, "title": "Energy Pilot", "message": text})
            except Exception:  # noqa: BLE001
                pass

    def snooze(self) -> None:
        u = self.update()
        self.ov.save({"update_snooze": {"until": time.time() + 7 * DAY_S, "version": (u or {}).get("version") or os.environ.get("BUILD_VERSION", "dev")}})

    async def fetch_answers(self, notify: bool = True) -> dict[str, Any]:
        body: dict[str, Any] = {"version": os.environ.get("BUILD_VERSION", "dev")}
        if self.on:  # how it is set up - names cleaned unless "Share my setup" is on (setupinfo.py)
            try:
                from . import setupinfo

                body["setup"] = {**setupinfo.collect(self.ov, bool(self.ov.settings.get("share_full"))), "full": bool(self.ov.settings.get("share_full"))}
            except Exception:  # noqa: BLE001
                body["setup"] = {"failed": True}
        d = await self._ask("/replies", body)
        if not d or "reports" not in d:
            return self.ov.settings.get("replies") or {}
        got = {"reports": d["reports"][:5], "notes": (d.get("notes") or [])[:5], "t": time.time()}
        self._keep_sent(got)
        if isinstance(d.get("latest"), dict) and d["latest"].get("version"):
            self.ov.save({"latest": d["latest"]})
            await self.fetch_changelog()
        newest = max((str(m.get("t") or "") for r in got["reports"] + got["notes"] for m in r.get("msgs") or [] if m.get("from") == "dev"), default="")
        seen = self.ov.settings.get("replies_seen")
        seen = seen if isinstance(seen, str) else ""
        self.ov.save({"replies": got, "replies_seen": max(newest, seen)})
        if notify and newest > seen:  # once per new comment - closing the issue changes nothing
            lang = str(self.ov.settings.get("language") or self.ov.ha.config.get("language") or "en")[:2]
            try:
                await self.ov.ha.call_service("persistent_notification", "create", {
                    "notification_id": "energy_pilot_answer", "title": "Energy Pilot", "message": NEW_ANSWER.get(lang, NEW_ANSWER["en"])})
            except Exception:  # noqa: BLE001
                pass
        if notify:
            await self._update_notices()
        return got

    def _keep_sent(self, got: dict[str, Any]) -> None:
        """What the user just sent is shown at once: GitHub may list a new comment only minutes later. Kept until
        GitHub has it (or an hour has gone)."""
        sent = [x for x in getattr(self, "_sent", []) if time.time() - x["t"] < 3600]
        for x in list(sent):
            r = next((r for r in got.get("reports") or [] if str(r.get("id")) == x["id"]), None)
            if r is None:
                continue
            msgs = r.setdefault("msgs", [])
            if any(m.get("from") == "you" and str(m.get("text") or "").strip() == x["text"] for m in msgs):
                sent.remove(x)  # GitHub has it now
            else:
                msgs.append({"from": "you", "text": x["text"], "t": x["iso"], **({"pics": x["pics"]} if x.get("pics") else {})})
        self._sent = sent

    async def write_back(self, report_id: str, text: str, images: list[dict[str, str]] | None = None) -> dict[str, Any]:
        d = await self._ask("/reply", {"id": str(report_id)[:40], "text": str(text or "")[:4000], "images": images or []})
        if d and d.get("ok"):
            from datetime import datetime, timezone

            self._sent = getattr(self, "_sent", []) + [{"id": str(report_id)[:40], "text": str(text or "")[:4000].strip(), "pics": len(images or []), "t": time.time(),
                                                         "iso": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}]
            got = await self.fetch_answers(notify=False)
            if "reports" in got and got.get("t", 0) < time.time() - 5:  # the fetch failed: shown from what's stored
                self._keep_sent(got)
                self.ov.save({"replies": got})
            return {"ok": True}
        return {"ok": False, "error": (d or {}).get("error", "unreachable")}

    # ---------- the daily round ----------
    async def run(self) -> None:
        """Every 10 minutes: the daily line when a day has gone, and the shared fixes once a day."""
        asyncio.get_running_loop().create_task(self.sky_loop())
        while True:
            try:
                now = time.time()
                if self.on and now - float(self.ov.settings.get("telemetry_sent") or 0) >= DAY_S:
                    if await self._post("daily", {"data": self.daily()}):
                        self.ov.save({"telemetry_sent": now})
                if self.hours_on:
                    await self.send_hours()
                if self.url and now - float((self.ov.settings.get("community") or {}).get("t") or 0) >= DAY_S:
                    await self.fetch_fixes()
                # every 10 minutes the first week after a report or an error, hourly until 60 days, then once a day
                every = self.answer_every()
                if every and now - float((self.ov.settings.get("replies") or {}).get("t") or 0) >= every:
                    await self.fetch_answers()
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Telemetry round failed", exc_info=True)
            await asyncio.sleep(600)

    def hours_line(self) -> dict[str, Any] | None:
        """Yesterday hour by hour, as the nightly review saw it: the house's use and the sun (forecast and real), the
        battery's level (planned and real) and the price - for the models trained on all houses. No clock times
        beyond the day, no names, no entities."""
        eng = getattr(self.ov, "engine", None)
        reports = (getattr(getattr(eng, "learning", None), "state", None) or {}).get("reports") or []
        last = reports[-1] if reports else None
        if not last or not last.get("hours") or last.get("day") == self.ov.settings.get("hours_sent_day"):
            return None
        rows = []
        for r in last["hours"][:25]:
            pair = lambda k: (list(r.get(k) or [None, None]) + [None, None])[:2]  # noqa: E731
            rows.append({"h": r.get("h"), "house": pair("house"), "sun": pair("sun"), "soc": pair("soc"), "price": r.get("price"),
                         "hl": r.get("hl")})  # the own forecast without the shared model (training/train.py)
        return {"day": last["day"], "hours": rows}

    async def send_hours(self) -> None:
        line = self.hours_line()
        if line and await self._post("hours", line):
            self.ov.save({"hours_sent_day": line["day"]})

    async def sky_loop(self) -> None:
        """The sky network (skynet.py), every quarter of an hour: this house's sun against its forecast and its grid,
        for its ~10 km cell - and back what the houses around see."""
        from . import skynet

        volt = None
        while True:
            try:
                eng = getattr(self.ov, "engine", None)
                home = eng.home() if eng else None
                if self.hours_on and home:
                    states = self.ov.ha.states
                    volt = volt or skynet.grid_voltage_entity(states)
                    ratio, sn = None, getattr(eng, "sun_now", None)
                    fl = (self.ov.flow() or {}) if hasattr(self.ov, "flow") else {}
                    pv = fl.get("sun", fl.get("pv"))  # the panels only - wind says nothing about the clouds
                    if pv is not None and sn and sn[1] >= 0.2:
                        from datetime import datetime

                        if 0 <= (datetime.now(sn[0].tzinfo) - sn[0]).total_seconds() < 3600:
                            ratio = round(max(0.0, float(pv)) / 1000 / sn[1], 2)
                    down = skynet.grid_down(states, volt)
                    if ratio is not None or down is not None:
                        d = await self._sky_post({"install": self.ov.settings.get("install_id"), "cell": skynet.cell(*home),
                                                  "ratio": ratio, "down": down})
                        if isinstance(d, dict) and isinstance(d.get("near"), list):
                            eng.sky.update(d["near"][:400])
            except Exception:  # noqa: BLE001 - never in the way
                _LOGGER.debug("Sky round failed", exc_info=True)
            await asyncio.sleep(skynet.EVERY_S)

    async def _sky_post(self, body: dict[str, Any]) -> dict[str, Any] | None:
        import aiohttp

        try:
            async with aiohttp.ClientSession() as s:
                async with s.post(f"{self.url}/sky", json=body, headers={"x-ep-client": "energy-pilot"},
                                  timeout=aiohttp.ClientTimeout(total=20)) as r:
                    return await r.json(content_type=None) if r.status == 200 else None
        except Exception:  # noqa: BLE001
            return None

    async def fetch_fixes(self) -> None:
        import aiohttp

        try:
            async with aiohttp.ClientSession() as s:
                async with s.get(f"{self.url}/fixes", timeout=aiohttp.ClientTimeout(total=20)) as r:
                    if r.status != 200:
                        return
                    d = await r.json(content_type=None)
        except Exception:  # noqa: BLE001
            return
        common = d.get("common") if isinstance(d.get("common"), dict) else {}
        # ("tune" was left out here, so the shared tuning never reached common.tune_start)
        self.ov.save({"community": {"fixes": (d.get("fixes") or [])[:500], "tested": d.get("tested") or {},
                                    "common": {k: v for k, v in common.items() if k in ("sun", "eff", "taper", "peers", "health", "tariff", "sensors", "tune", "house_model", "react", "cars") and isinstance(v, dict)},
                                    "t": time.time()}})
        # The shared house model (sharedmodel.py): fetched once per version, dropped when the worker names none
        try:
            from . import sharedmodel

            async with aiohttp.ClientSession() as s:
                await sharedmodel.refresh(s, self.url, self.ov.file.parent, common.get("house_model"))
        except Exception:  # noqa: BLE001 - the blend runs as before without it
            _LOGGER.debug("Shared house model not fetched", exc_info=True)


class ErrorHandler(logging.Handler):
    """Hands Energy Pilot's own errors (with a traceback) to telemetry."""

    def __init__(self, telemetry: Telemetry) -> None:
        super().__init__(level=logging.WARNING)
        self.t = telemetry

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.t.error(record)
        except Exception:  # noqa: BLE001
            pass


def _network(exc: BaseException) -> bool:
    """Home Assistant restarting or the network gone (502, timeout, no connection) - not a fault in the app."""
    import asyncio

    if isinstance(exc, (asyncio.TimeoutError, TimeoutError, ConnectionError)):
        return True
    try:
        import aiohttp
    except ImportError:
        return False
    if isinstance(exc, aiohttp.ClientResponseError):
        return exc.status >= 500
    return isinstance(exc, aiohttp.ClientConnectionError)
