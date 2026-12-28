"""Added from HACS: with the Supervisor the app is installed (its store added), started and waited for; already
running it just connects; stopped it is started; without the Supervisor the app's address is asked for (Docker)."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from homeassistant import config_entries
from homeassistant.components.hassio import AddonError, AddonState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.energy_pilot import config_flow as cf

DOMAIN = "energy_pilot"


def _mgr(states, hostname="55081cca-energy-pilot"):
    """A stand-in for Home Assistant's AddonManager: its info goes through `states` (an error = not in the store)."""
    seq = list(states)

    async def info():
        s = seq.pop(0) if len(seq) > 1 else seq[0]
        if s is AddonError:
            raise AddonError("not found")
        return SimpleNamespace(state=s, hostname=hostname if s != AddonState.NOT_INSTALLED else None)

    return SimpleNamespace(async_get_addon_info=AsyncMock(side_effect=info), async_install_addon=AsyncMock(),
                           async_start_addon=AsyncMock())


def _client():
    return SimpleNamespace(store=SimpleNamespace(repositories_list=AsyncMock(return_value=[]), add_repository=AsyncMock()))


async def _run(hass, mgr, client=None, supervisor=True, ok=True):
    with patch.object(cf, "_supervisor", return_value=supervisor), patch.object(cf.EnergyPilotFlow, "_manager", return_value=mgr), \
            patch("homeassistant.components.hassio.get_supervisor_client", return_value=client or _client()), \
            patch.object(cf.EnergyPilotFlow, "_ok", AsyncMock(return_value=ok)), patch.object(cf, "WAIT_S", 3), \
            patch("asyncio.sleep", AsyncMock()), patch("custom_components.energy_pilot.async_setup_entry", AsyncMock(return_value=True)):
        r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        steps = [r]
        for _ in range(4):
            if r["type"] in (FlowResultType.CREATE_ENTRY, FlowResultType.ABORT) or (r["type"] == FlowResultType.FORM and r["step_id"] == "address"):
                break
            if r["type"] in (FlowResultType.SHOW_PROGRESS, FlowResultType.SHOW_PROGRESS_DONE):
                await hass.async_block_till_done()
                r = await hass.config_entries.flow.async_configure(r["flow_id"])
            else:
                r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
            steps.append(r)
        return steps


async def test_not_installed_adds_the_store_installs_starts_and_connects(hass: HomeAssistant):
    mgr, client = _mgr([AddonError, AddonState.NOT_RUNNING, AddonState.RUNNING]), _client()
    steps = await _run(hass, mgr, client)
    assert steps[0]["type"] == FlowResultType.FORM and steps[0]["step_id"] == "app"  # one screen first
    assert steps[-1]["type"] == FlowResultType.CREATE_ENTRY and steps[-1]["data"] == {"url": "http://55081cca-energy-pilot:8099"}
    client.store.add_repository.assert_awaited_once()
    assert client.store.add_repository.await_args.args[0].repository == "https://github.com/Clahen86/Energy-pilot"
    mgr.async_install_addon.assert_awaited_once()
    mgr.async_start_addon.assert_awaited_once()


async def test_already_running_just_connects(hass: HomeAssistant):
    mgr = _mgr([AddonState.RUNNING])
    steps = await _run(hass, mgr)
    assert steps[-1]["type"] == FlowResultType.CREATE_ENTRY and steps[-1]["data"]["url"] == "http://55081cca-energy-pilot:8099"
    assert all(s.get("step_id") != "app" for s in steps)
    mgr.async_install_addon.assert_not_awaited()
    mgr.async_start_addon.assert_not_awaited()


async def test_installed_but_stopped_is_started(hass: HomeAssistant):
    mgr = _mgr([AddonState.NOT_RUNNING, AddonState.NOT_RUNNING, AddonState.RUNNING])
    steps = await _run(hass, mgr)
    assert steps[0]["type"] in (FlowResultType.SHOW_PROGRESS, FlowResultType.SHOW_PROGRESS_DONE)
    assert steps[-1]["type"] == FlowResultType.CREATE_ENTRY
    mgr.async_start_addon.assert_awaited_once()
    mgr.async_install_addon.assert_not_awaited()


async def test_an_app_that_never_answers_says_so(hass: HomeAssistant):
    steps = await _run(hass, _mgr([AddonState.RUNNING]), ok=False)
    assert steps[-1]["type"] == FlowResultType.ABORT and steps[-1]["reason"] == "not_answering"


async def test_without_supervisor_the_address_is_asked(hass: HomeAssistant):
    steps = await _run(hass, _mgr([AddonState.RUNNING]), supervisor=False)
    assert steps[-1]["type"] == FlowResultType.FORM and steps[-1]["step_id"] == "address"
    assert "readme_url" in (steps[-1].get("description_placeholders") or {})


async def test_the_old_repository_says_where_it_moved(hass: HomeAssistant):
    from pathlib import Path

    from homeassistant.helpers import issue_registry as ir

    import custom_components.energy_pilot as ep

    mark = Path(ep.__file__).parent / "installed_from_old_repo"
    reg = ir.async_get(hass)
    ep._moved_notice(hass)
    assert reg.async_get_issue(DOMAIN, "moved_repo") is None  # the new repository: nothing
    mark.write_text("")
    try:
        ep._moved_notice(hass)
        assert reg.async_get_issue(DOMAIN, "moved_repo") is not None
    finally:
        mark.unlink()
    ep._moved_notice(hass)
    assert reg.async_get_issue(DOMAIN, "moved_repo") is None
