"""Found by itself when the app runs in Home Assistant; added from HACS, the app is installed for you first (Supervisor);
in Docker, give the app's address."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.hassio import HassioServiceInfo

from . import DOMAIN

_LOGGER = logging.getLogger(__name__)

ADDON_REPO = "https://github.com/Clahen86/Energy-pilot"
# The Supervisor names a store app by its repository: the first 8 of sha1(the repository's address, lower case),
# then the app's own slug - sha1("https://github.com/clahen86/energy-pilot")[:8] = 55081cca
ADDON_SLUG = "55081cca_energy_pilot"
ADDON_PORT = 8099
README_INSTALL = "https://github.com/Clahen86/Energy-pilot#install"
WAIT_S = 180  # the app's first start (its image is pulled while installing): until it answers


def _supervisor(hass: Any) -> bool:
    try:
        from homeassistant.helpers.hassio import is_hassio
    except ImportError:  # (an older Home Assistant)
        from homeassistant.components.hassio import is_hassio
    return bool(is_hassio(hass))


class EnergyPilotFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._url: str | None = None
        self._task: asyncio.Task | None = None
        self._failed: str | None = None
        self._addon_state: str | None = None  # "missing", "stopped" or "running"

    async def _ok(self, url: str) -> bool:
        try:
            async with async_get_clientsession(self.hass).get(f"{url.rstrip('/')}/api/overview", allow_redirects=False,
                                                              timeout=aiohttp.ClientTimeout(total=8)) as r:
                if r.status != 200:
                    return False
                d = await r.json(content_type=None)
                return isinstance(d, dict) and ("flow" in d or "decision" in d)  # Energy Pilot itself, not a login page
        except (aiohttp.ClientError, TimeoutError, ValueError):
            return False

    # ---------- found by itself (the app announces itself) ----------
    async def async_step_hassio(self, discovery_info: HassioServiceInfo) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        cfg = discovery_info.config
        self._url = f"http://{cfg['host']}:{cfg['port']}"
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="Energy Pilot", data={"url": self._url})
        return self.async_show_form(step_id="confirm")

    # ---------- added by hand (from HACS) ----------
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is None and _supervisor(self.hass):
            return await self.async_step_app()
        return await self.async_step_address(user_input)

    def _manager(self) -> Any:
        from homeassistant.components.hassio import AddonManager

        return AddonManager(self.hass, _LOGGER, "Energy Pilot", ADDON_SLUG)

    async def async_step_app(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """With the Supervisor: the app installed (and its store added) and started for you, then connected."""
        from homeassistant.components.hassio import AddonError, AddonState

        if self._addon_state is None:
            try:
                info = await self._manager().async_get_addon_info()
            except AddonError:  # its store isn't added yet: Supervisor doesn't know the app
                self._addon_state = "missing"
            else:
                if info.state == AddonState.RUNNING and info.hostname:
                    self._addon_state = "running"
                    self._url = f"http://{info.hostname}:{ADDON_PORT}"
                elif info.state == AddonState.NOT_INSTALLED:
                    self._addon_state = "missing"
                else:
                    self._addon_state = "stopped"
        if self._addon_state == "missing" and user_input is None:
            return self.async_show_form(step_id="app")  # one screen: "Energy Pilot needs its app - it's installed now"
        return await self.async_step_install()

    async def async_step_install(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._task is None:
            self._task = self.hass.async_create_task(self._get_app_going())
        if not self._task.done():
            action = {"missing": "install", "stopped": "start"}.get(self._addon_state or "", "wait")
            return self.async_show_progress(step_id="install", progress_action=action, progress_task=self._task)
        try:
            self._task.result()
        except Exception as err:  # noqa: BLE001 - said in plain words on the next screen
            _LOGGER.warning("Energy Pilot's app couldn't be set up: %s", err)
            self._failed = self._failed or "install_failed"
        return self.async_show_progress_done(next_step_id="done" if not self._failed else "failed")

    async def _get_app_going(self) -> None:
        from homeassistant.components.hassio import AddonError, AddonState, get_supervisor_client

        mgr = self._manager()
        if self._addon_state == "missing":
            try:
                client = get_supervisor_client(self.hass)
                repos = await client.store.repositories_list()
                if not any(r.slug == ADDON_SLUG.split("_")[0] or str(r.source).rstrip("/").lower() == ADDON_REPO.lower() for r in repos):
                    from aiohasupervisor.models import StoreAddRepository

                    await client.store.add_repository(StoreAddRepository(repository=ADDON_REPO))
                await mgr.async_install_addon()
            except Exception:
                self._failed = "install_failed"
                raise
        try:
            info = await mgr.async_get_addon_info()
            if info.state != AddonState.RUNNING:
                await mgr.async_start_addon()
                info = await mgr.async_get_addon_info()
        except AddonError:
            self._failed = "start_failed"
            raise
        self._url = f"http://{info.hostname or ADDON_SLUG.replace('_', '-')}:{ADDON_PORT}"
        for _ in range(WAIT_S // 3):
            if await self._ok(self._url):
                return
            await asyncio.sleep(3)
        self._failed = "not_answering"
        raise TimeoutError("the app didn't answer")

    async def async_step_done(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_create_entry(title="Energy Pilot", data={"url": self._url})

    async def async_step_failed(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_abort(reason=self._failed or "install_failed", description_placeholders={"readme_url": README_INSTALL})

    # ---------- Docker / Core: the app runs elsewhere ----------
    async def async_step_address(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            if await self._ok(user_input["url"]):
                return self.async_create_entry(title="Energy Pilot", data={"url": user_input["url"].rstrip("/")})
            errors["base"] = "cannot_connect"
        return self.async_show_form(step_id="address", data_schema=vol.Schema({vol.Required("url", default="http://homeassistant.local:8099"): str}),
                                    errors=errors, description_placeholders={"readme_url": README_INSTALL})

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A new address for the app (Docker moved, another port) - without removing and adding it again."""
        entry = self._get_reconfigure_entry()
        errors = {}
        if user_input is not None:
            url = user_input["url"].rstrip("/")
            if await self._ok(url):
                return self.async_update_reload_and_abort(entry, data_updates={"url": url})
            errors["base"] = "cannot_connect"
        return self.async_show_form(step_id="reconfigure", data_schema=vol.Schema({vol.Required("url", default=entry.data.get("url", "")): str}),
                                    errors=errors)
