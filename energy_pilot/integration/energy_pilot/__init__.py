"""Energipilot in Home Assistant: buttons and sensors for the Energy Pilot app (it does the thinking)."""

from __future__ import annotations

from datetime import timedelta
import logging
import re
from time import monotonic  # (not "import time": the time platform module takes that name in this package)
from typing import Any

import aiohttp

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

_LOGGER = logging.getLogger(__name__)
DOMAIN = "energy_pilot"
PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.DATE, Platform.NUMBER, Platform.SELECT, Platform.SENSOR, Platform.SWITCH, Platform.TIME]
CARD_URL = "/energy_pilot/energipilot-card.js"
OLD_CARD = "/local/energipilot/"  # where the app put the card before (it needed write access to Home Assistant's folder)


class CardView(HomeAssistantView):
    """The dashboard card, fetched from the app - so it follows the app's version, and the app needs no access to
    Home Assistant's folder. Public like any other card file (a script, no data)."""

    url = CARD_URL
    name = "energy_pilot:card"
    requires_auth = False

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def get(self, request: web.Request) -> web.Response:
        entries = self.hass.config_entries.async_entries(DOMAIN)
        if not entries:
            return web.Response(status=404)
        url = entries[0].data["url"].rstrip("/")
        try:
            async with async_get_clientsession(self.hass).get(f"{url}/static/energipilot-card.js", timeout=aiohttp.ClientTimeout(total=10)) as r:
                r.raise_for_status()
                body = await r.read()
        except (aiohttp.ClientError, TimeoutError):
            return web.Response(status=503, text="// Energy Pilot isn't answering", content_type="application/javascript")
        return web.Response(body=body, content_type="application/javascript", headers={"Cache-Control": "no-cache"})


class SceneStaticView(HomeAssistantView):
    """Public renderer and artwork used by the dashboard card."""

    url = "/energy_pilot/static/scenes.js"
    extra_urls = ["/energy_pilot/static/art/scenes/{filename}"]
    name = "energy_pilot:scene_static"
    requires_auth = False
    _art_name = re.compile(
        r"(?:future|realistic|nature)-(?:"
        r"(?:wide-)?(?:day|dusk|night)(?:-nocar|-nobatt|-none)?|mask-(?:pv|grid|batt|ev|home|level-[1-5]))\.webp"
        # the clouds and fog drifting over the designs (Energy Pilot 1.49.0)
        r"|wx-(?:clouds-light|clouds-dark|fog-light|fog-night|fog-holo)\.webp"
    )

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def get(self, request: web.Request, filename: str | None = None) -> web.Response:
        if filename is None:
            path, content_type, cache = "scenes.js", "application/javascript", "no-cache"
        elif self._art_name.fullmatch(filename):
            path, content_type, cache = f"art/scenes/{filename}", "image/webp", "public, max-age=86400"
        else:
            return web.Response(status=404)
        entries = self.hass.config_entries.async_entries(DOMAIN)
        if not entries:
            return web.Response(status=404)
        url = entries[0].data["url"].rstrip("/")
        try:
            async with async_get_clientsession(self.hass).get(
                f"{url}/static/{path}", allow_redirects=False, timeout=aiohttp.ClientTimeout(total=10)
            ) as response:
                if response.status != 200:
                    return web.Response(status=404 if response.status == 404 else 503)
                body = await response.read()
        except (aiohttp.ClientError, TimeoutError):
            return web.Response(status=503)
        return web.Response(body=body, content_type=content_type, headers={"Cache-Control": cache})


class AppView(HomeAssistantView):
    """Energy Pilot on a phone without Home Assistant's login: /energy_pilot/app/<link>/ - the app itself is behind it,
    reached from here. The link is the key: the app knows each one, what it may (look, or also change), and refuses any
    other. The app's own access stays as it was (only from Home Assistant)."""

    url = "/energy_pilot/app/{token}/{path:.*}"
    extra_urls = ["/energy_pilot/app/{token}"]
    name = "energy_pilot:app"
    requires_auth = False

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def _go(self, request: web.Request, token: str, path: str = "") -> web.StreamResponse:
        entries = self.hass.config_entries.async_entries(DOMAIN)
        if not entries or len(token) < 20 or not all(c.isalnum() or c in "-_" for c in token) or ".." in path or "//" in path:
            return web.Response(status=404)
        if not request.path.startswith(f"/energy_pilot/app/{token}/"):
            raise web.HTTPFound(f"/energy_pilot/app/{token}/")  # the page's own links are relative to the folder
        url = entries[0].data["url"].rstrip("/")
        body = await request.read() if request.method not in ("GET", "HEAD") else None
        headers = {"X-EP-Link": token}
        if ct := request.headers.get("Content-Type"):
            headers["Content-Type"] = ct
        try:
            async with async_get_clientsession(self.hass).request(
                    request.method, f"{url}/{path}", params=request.query, data=body, headers=headers,
                    allow_redirects=False, timeout=aiohttp.ClientTimeout(total=60)) as r:
                data = await r.read()
                # the address is the key: kept out of caches and out of other sites' "came from"
                return web.Response(body=data, status=r.status, content_type=r.content_type,
                                    headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
        except (aiohttp.ClientError, TimeoutError):
            return web.Response(status=503, text="Energy Pilot isn't answering")

    async def get(self, request: web.Request, token: str, path: str = "") -> web.StreamResponse:
        return await self._go(request, token, path)

    async def post(self, request: web.Request, token: str, path: str = "") -> web.StreamResponse:
        return await self._go(request, token, path)


async def _card(hass: HomeAssistant) -> None:
    """Serve the card and load it on every dashboard; drop the old copy's resource the app made in /local/."""
    from homeassistant.components.frontend import add_extra_js_url

    if hass.data.setdefault(DOMAIN, {}).get("card"):
        return
    hass.http.register_view(CardView(hass))
    hass.http.register_view(SceneStaticView(hass))
    hass.http.register_view(AppView(hass))
    add_extra_js_url(hass, CARD_URL)
    hass.data[DOMAIN]["card"] = True
    try:
        ll = hass.data.get("lovelace")
        res = getattr(ll, "resources", None) or (ll.get("resources") if isinstance(ll, dict) else None)
        if res is None or not hasattr(res, "async_items"):
            return
        if not getattr(res, "loaded", True):
            await res.async_load()
            res.loaded = True
        for item in list(res.async_items()):
            if OLD_CARD in str(item.get("url")):
                await res.async_delete_item(item["id"])
                _LOGGER.info("Removed the old card resource %s - the card now comes from the integration", item.get("url"))
    except Exception:  # noqa: BLE001 - the old resource just stays; the card guards against loading twice
        _LOGGER.debug("Could not tidy the old card resource", exc_info=True)


GUARD_AFTER_S = 600  # Energy Pilot silent this long (an update restarts it in a minute or two): the battery back to normal
GUARD_NOTE = "energy_pilot_guard"
# Only plain settings may be sent by the guard - never anything else, whatever the app's answer says
ALLOWED = {("number", "set_value"), ("select", "select_option"), ("switch", "turn_on"), ("switch", "turn_off")}


class Guard:
    """The way back to normal, and sending it once when the app has been silent for GUARD_AFTER_S."""

    def __init__(self, hass: HomeAssistant) -> None:
        from homeassistant.helpers.storage import Store

        self.hass = hass
        self.store = Store(hass, 1, f"{DOMAIN}.guard")
        self.fallback: dict[str, list[dict[str, Any]]] = {}
        self.since: float | None = None  # silent since (monotonic)
        self.task = None
        self.loaded = False

    async def load(self) -> None:
        if not self.loaded:
            self.loaded = True
            got = await self.store.async_load() or {}
            self.fallback = got.get("fallback") or {}

    async def answered(self, control: dict[str, Any]) -> None:
        await self.load()
        self.since = None
        if self.task and not self.task.done():
            self.task.cancel()  # back while sending: the app has the last word
        fb = guard_calls(control)
        if fb != self.fallback:
            self.fallback = fb
            await self.store.async_save({"fallback": fb})
        from homeassistant.components import persistent_notification

        persistent_notification.async_dismiss(self.hass, GUARD_NOTE)

    def silent(self) -> None:
        now = monotonic()
        if self.since is None:
            self.since = now
        if self.fallback and now - self.since >= GUARD_AFTER_S and not (self.task and not self.task.done()):
            calls = [c for part in sorted(self.fallback) for c in self.fallback[part]]
            self.task = self.hass.async_create_task(self._send(calls))

    async def _send(self, calls: list[dict[str, Any]]) -> None:
        """In order, one at a time (an inverter takes one change at a time); then says what happened."""
        import asyncio

        from homeassistant.components import persistent_notification

        _LOGGER.warning("Energy Pilot hasn't answered for %d minutes - the battery is put back to normal (%d calls)",
                        GUARD_AFTER_S // 60, len(calls))
        failed = 0
        for c in calls:
            try:
                await self.hass.services.async_call(c["domain"], c["service"], dict(c.get("data") or {}), blocking=True)
            except Exception as err:  # noqa: BLE001 - the rest is still sent
                failed += 1
                _LOGGER.warning("Energy Pilot guard: %s.%s failed: %s", c.get("domain"), c.get("service"), err)
            await asyncio.sleep(1.5)
        # Sent: not again (kept on disk until now, so a restart halfway sends it all again)
        self.fallback = {}
        await self.store.async_save({"fallback": {}})
        da = str(self.hass.config.language or "").startswith(("da", "nb", "no"))
        if failed == len(calls):
            msg = ("Energy Pilot har ikke svaret i 10 minutter, og batteriet kunne ikke sættes tilbage til normal. "
                   "Se efter i batteriets egen app." if da else
                   "Energy Pilot hasn't answered for 10 minutes, and the battery couldn't be put back to normal. "
                   "Check the battery's own app.")
        elif failed:
            msg = (f"Energy Pilot har ikke svaret i 10 minutter. Batteriet blev sat tilbage til normal, men {failed} af "
                   f"{len(calls)} indstillinger blev ikke taget imod – se efter i batteriets egen app."
                   if da else f"Energy Pilot hasn't answered for 10 minutes. The battery was put back to normal, but {failed} "
                   f"of {len(calls)} settings weren't taken - check the battery's own app.")
        else:
            msg = ("Energy Pilot har ikke svaret i 10 minutter, så batteriet er sat tilbage til normal drift. "
                   "Energy Pilot styrer igen, så snart den kører." if da else
                   "Energy Pilot hasn't answered for 10 minutes, so the battery was put back to normal. "
                   "Energy Pilot takes over again as soon as it runs.")
        persistent_notification.async_create(self.hass, msg, title="Energy Pilot", notification_id=GUARD_NOTE)


class Pilot(DataUpdateCoordinator[dict[str, Any]]):
    """Asks the app every 15 seconds; sends what the buttons are set to.

    And keeps guard: while Energy Pilot holds a battery in a forced mode on an inverter that keeps it until told
    otherwise (a Powerwall's reserve, Enphase's grid charging), the app says how to put it back to normal. Should the
    app stop answering for 10 minutes (crashed, stopped, its machine gone), Home Assistant sends that by itself, once,
    and says so. The way back is kept on disk, so it holds over a restart of Home Assistant too. When the app answers
    again it takes over as before."""

    def __init__(self, hass: HomeAssistant, url: str) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=timedelta(seconds=15))
        self.url = url.rstrip("/")
        self.session = async_get_clientsession(hass)
        self.guard = Guard(hass)

    async def _async_update_data(self) -> dict[str, Any]:
        t = aiohttp.ClientTimeout(total=10)
        try:
            # The control status first: the guard goes by it alone (the app answering), not by the other two
            async with self.session.get(f"{self.url}/api/control", headers={"X-EP-Guard": "1", **self._outside()}, timeout=t) as r:
                control = await r.json() if r.status == 200 else None
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            self.guard.silent()
            raise UpdateFailed(f"Energy Pilot isn't answering: {err}") from err
        if control is None:
            self.guard.silent()  # an answer without the status: the way back kept, the clock not reset
            control = {}
        else:
            await self.guard.answered(control)
        try:
            async with self.session.get(f"{self.url}/api/overview", timeout=t) as r:
                r.raise_for_status()
                data = await r.json()
            async with self.session.get(f"{self.url}/api/settings", timeout=t) as r:
                data["settings_full"] = (await r.json()).get("settings", {})
        except (aiohttp.ClientError, TimeoutError) as err:
            raise UpdateFailed(f"Energy Pilot isn't answering: {err}") from err
        data["control"] = control
        return data

    def _outside(self) -> dict[str, str]:
        """Home Assistant's address from outside (Nabu Casa or its own), for the phone links the app shows."""
        try:
            from homeassistant.helpers.network import NoURLAvailableError, get_url

            return {"X-EP-Outside": get_url(self.hass, allow_internal=False, prefer_cloud=True)}
        except (NoURLAvailableError, ImportError):
            return {}
        except Exception:  # noqa: BLE001 - only the address for the links
            return {}

    async def post(self, path: str, body: dict[str, Any]) -> None:
        async with self.session.post(f"{self.url}{path}", json=body, timeout=aiohttp.ClientTimeout(total=20)) as r:
            r.raise_for_status()
        await self.async_request_refresh()


def guard_calls(control: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """part -> the calls that put it back to normal, from the app's control status (only the parts it holds now)."""
    out = {}
    for part, st in (control or {}).items():
        fb = st.get("fallback") if isinstance(st, dict) else None
        if isinstance(fb, list) and fb:
            out[part] = [c for c in fb if isinstance(c, dict) and (c.get("domain"), c.get("service")) in ALLOWED
                         and isinstance(c.get("data"), dict)
                         and str(c["data"].get("entity_id") or "").startswith(f"{c['domain']}.")]
    return {k: v for k, v in out.items() if v}


def _moved_notice(hass: HomeAssistant) -> None:
    """Installed from the old companion repository (its copy carries this marker): Energy Pilot is one repository now -
    a repair says how to switch. The new repository's copy has no marker, so it never shows there."""
    from pathlib import Path

    from homeassistant.helpers import issue_registry as ir

    if (Path(__file__).parent / "installed_from_old_repo").exists():
        ir.async_create_issue(hass, DOMAIN, "moved_repo", is_fixable=False, severity=ir.IssueSeverity.WARNING,
                              translation_key="moved_repo", learn_more_url="https://github.com/Clahen86/Energy-pilot",
                              translation_placeholders={"repo": "https://github.com/Clahen86/Energy-pilot"})
    else:
        ir.async_delete_issue(hass, DOMAIN, "moved_repo")


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    pilot = Pilot(hass, entry.data["url"])
    # The guard from before a restart: kept while the app doesn't answer (setup is then tried again and again by
    # Home Assistant - the same guard, so its clock runs on)
    guards = hass.data.setdefault(DOMAIN, {}).setdefault("guards", {})
    pilot.guard = guards.setdefault(entry.entry_id, pilot.guard)
    await pilot.guard.load()
    await pilot.async_config_entry_first_refresh()
    entry.runtime_data = pilot
    _moved_notice(hass)
    await _card(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    from . import llm_tools

    if undo := llm_tools.register(hass):  # the tools your AI may look things up with (turned on in the AI's settings)
        entry.async_on_unload(undo)

    _services(hass)

    # An extra car added, removed, renamed or given its level in the app: its entities follow (a reload).
    seen = _cars_key(pilot.data)

    def _check() -> None:
        if pilot.last_update_success and _cars_key(pilot.data) != seen:
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(pilot.async_add_listener(_check))
    entry.async_on_unload(pilot.async_add_listener(lambda: _repairs(hass, pilot)))
    # also on its own clock: the coordinator tells its listeners only once when the app stops answering
    from homeassistant.helpers.event import async_track_time_interval

    @callback
    def _tick(_now: Any) -> None:  # in the event loop: the issue registry may only be changed there
        _repairs(hass, pilot)

    entry.async_on_unload(async_track_time_interval(hass, _tick, timedelta(minutes=1)))
    _repairs(hass, pilot)
    return True


def _repairs(hass: HomeAssistant, pilot: Pilot) -> None:
    """Home Assistant's own Repairs: a warning in the app's self-check, or the app not answering for 15 minutes - each
    one issue that goes away by itself when it is fixed (the app says what and how)."""
    from homeassistant.helpers import issue_registry as ir

    now = monotonic()
    if pilot.last_update_success:
        pilot.down_since = None
        ir.async_delete_issue(hass, DOMAIN, "unreachable")
        keys = [k for k in ((pilot.data or {}).get("problem") or {}).get("keys") or [] if k]
        if keys:
            ir.async_create_issue(hass, DOMAIN, "warnings", is_fixable=False, severity=ir.IssueSeverity.WARNING,
                                  translation_key="warnings", translation_placeholders={"n": str(len(keys))})
        else:
            ir.async_delete_issue(hass, DOMAIN, "warnings")
        return
    pilot.down_since = getattr(pilot, "down_since", None) or now
    if now - pilot.down_since > 900:
        ir.async_create_issue(hass, DOMAIN, "unreachable", is_fixable=False, severity=ir.IssueSeverity.ERROR,
                              translation_key="unreachable", translation_placeholders={"url": pilot.url})


def _services(hass: HomeAssistant) -> None:
    """energy_pilot.charge_to / cancel_charge_to - "charge the battery to X % by then" for automations (a planned power
    cut): Energy Pilot keeps control and fills it in the cheapest hours before, once."""
    import voluptuous as vol

    from homeassistant.core import ServiceCall, SupportsResponse
    from homeassistant.exceptions import HomeAssistantError
    import homeassistant.helpers.config_validation as cv

    if hass.services.has_service(DOMAIN, "charge_to"):
        return

    async def _send(body: dict[str, Any], path: str = "/api/charge_to") -> None:
        entries = [e for e in hass.config_entries.async_entries(DOMAIN) if getattr(e, "runtime_data", None)]
        if not entries:
            raise HomeAssistantError("Energy Pilot isn't set up")
        pilot: Pilot = entries[0].runtime_data
        try:
            async with pilot.session.post(f"{pilot.url}{path}", json=body, timeout=aiohttp.ClientTimeout(total=20)) as r:
                if r.status == 400:
                    raise HomeAssistantError(f"Energy Pilot: {(await r.json()).get('error')}")
                if r.status == 404:
                    raise HomeAssistantError("Update the Energy Pilot app to use this action")
                r.raise_for_status()
                if warn := (await r.json()).get("warning"):
                    _LOGGER.warning("Energy Pilot: %s", warn)
        except (aiohttp.ClientError, TimeoutError) as err:
            raise HomeAssistantError(f"Energy Pilot isn't answering: {err}") from err
        await pilot.async_request_refresh()

    async def charge_to(call: ServiceCall) -> None:
        body: dict[str, Any] = {"soc": call.data["soc"], "time": call.data["time"].strftime("%H:%M:%S")}
        if call.data.get("date"):
            body["date"] = call.data["date"].isoformat()
        await _send(body)

    async def cancel(_call: ServiceCall) -> None:
        await _send({"clear": True})

    hass.services.async_register(DOMAIN, "charge_to", charge_to, schema=vol.Schema({
        vol.Required("soc"): vol.All(vol.Coerce(float), vol.Range(min=5, max=100)),
        vol.Required("time"): cv.time,
        vol.Optional("date"): cv.date,
    }))
    hass.services.async_register(DOMAIN, "cancel_charge_to", cancel)

    async def planned_run(call: ServiceCall) -> None:
        """energy_pilot.planned_run (#228): Home Assistant will start something by itself (a dishwasher at the time
        best_start gave) - Energy Pilot shows it and counts its power in the plan. It starts nothing."""
        from homeassistant.util import dt as dt_util

        body: dict[str, Any] = {"name": call.data["name"]}
        if call.data.get("cancel"):
            body["cancel"] = True
        else:
            if "start" not in call.data or "minutes" not in call.data:
                raise HomeAssistantError("Energy Pilot: start and minutes are needed")
            start = call.data["start"]
            start = dt_util.as_local(start if start.tzinfo else start.replace(tzinfo=dt_util.get_default_time_zone()))
            body.update({"start": start.isoformat(), "minutes": call.data["minutes"]})
            if call.data.get("kwh") is not None:
                body["kwh"] = call.data["kwh"]
        await _send(body, "/api/planned_run")

    hass.services.async_register(DOMAIN, "planned_run", planned_run, schema=vol.Schema({
        vol.Required("name"): vol.All(cv.string, vol.Length(min=1, max=60)),
        vol.Optional("start"): cv.datetime,
        vol.Optional("minutes"): vol.All(vol.Coerce(int), vol.Range(min=5, max=720)),
        vol.Optional("kwh"): vol.All(vol.Coerce(float), vol.Range(min=0.05, max=100)),
        vol.Optional("cancel", default=False): cv.boolean,
    }))

    async def best(call: ServiceCall) -> dict[str, Any]:
        """energy_pilot.best_start: the cheapest time to start something that runs a while (a dishwasher started from
        the owner's own button or script) - from Energy Pilot's plan, its own spare sun counted. Answered, not done."""
        from homeassistant.util import dt as dt_util

        from .llm_tools import _hours, best_start

        entries = [e for e in hass.config_entries.async_entries(DOMAIN) if getattr(e, "runtime_data", None)]
        if not entries or not entries[0].runtime_data.data:
            raise HomeAssistantError("Energy Pilot isn't set up")
        data = entries[0].runtime_data.data
        run = float(call.data["run_hours"])
        kwh = call.data.get("kwh")
        load = float(kwh) / run if kwh else 1.0
        within = float(call.data.get("within_hours") or 24)
        if by := call.data.get("finish_by"):
            by = dt_util.as_local(by if by.tzinfo else by.replace(tzinfo=dt_util.get_default_time_zone()))
            within = min(within, (by - dt_util.now()).total_seconds() / 3600 - run)
            if within < 0:
                raise HomeAssistantError("Energy Pilot: it can't finish by then any more")
        got = best_start(_hours(data), run, within, load)
        if not got:
            raise HomeAssistantError("Energy Pilot: no prices that far ahead yet")
        return {"currency": data.get("currency"), "run_hours": run, **got}

    hass.services.async_register(DOMAIN, "best_start", best, schema=vol.Schema({
        vol.Required("run_hours"): vol.All(vol.Coerce(float), vol.Range(min=0.25, max=24)),
        vol.Optional("kwh"): vol.All(vol.Coerce(float), vol.Range(min=0.05, max=100)),
        vol.Optional("finish_by"): cv.datetime,
        vol.Optional("within_hours"): vol.All(vol.Coerce(float), vol.Range(min=0, max=48)),
    }), supports_response=SupportsResponse.ONLY)


def _cars_key(data: dict[str, Any] | None) -> list:
    ev = (data or {}).get("ev") or {}
    return [bool(ev.get("car")), bool(ev.get("soc_known"))] + [
        (c.get("n"), c.get("name"), bool(c.get("soc_known")), bool(c.get("car"))) for c in (data or {}).get("cars") or []]


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    from homeassistant.helpers import issue_registry as ir

    for issue in ("warnings", "unreachable"):
        ir.async_delete_issue(hass, DOMAIN, issue)
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)  # the actions stay (they say if it's gone)
