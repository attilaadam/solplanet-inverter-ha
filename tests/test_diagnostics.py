"""Tests for the config entry diagnostics."""

from __future__ import annotations

import json

from aiohttp import ClientConnectionError
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.diagnostics import get_diagnostics_for_config_entry
from pytest_homeassistant.typing import ClientSessionGenerator

from .common import HOST, INVERTER, INVERTER_DATA, MODEL, FakeLocalApi

ENTRY = {"entry": {"host": "**REDACTED**", "model": MODEL}, "options": {"interval": 60}}


async def test_diagnostics_show_the_values_of_the_last_poll_with_identifiers_redacted(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    api: FakeLocalApi,
    config_entry: MockConfigEntry,
) -> None:
    api.inverter_data[INVERTER] = INVERTER_DATA | {"tmp": 0x8000}
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, config_entry)

    assert diagnostics.keys() == {"entry", "options", "state", "coordinator"}
    assert diagnostics | ENTRY == diagnostics
    assert diagnostics["state"] == "loaded"
    health = diagnostics["coordinator"]
    assert health.keys() == {"last_update_success", "telemetry"}
    assert health["last_update_success"] is True
    telemetry = health["telemetry"]
    assert telemetry["status"] == "normal"
    assert telemetry["error"] == "no_error"
    assert telemetry["ac_power"] == INVERTER_DATA["pac"]
    assert telemetry["temperature"] is None
    assert len(telemetry["phase_power"]) == 3
    assert len(telemetry["mppt_power"]) == 2

    exported = json.dumps(diagnostics)
    for identifier in (HOST, INVERTER):
        assert identifier not in exported


async def test_diagnostics_after_a_failed_poll(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    api: FakeLocalApi,
    loaded_entry: MockConfigEntry,
) -> None:
    api.inverter_data[INVERTER] = ClientConnectionError()
    await loaded_entry.runtime_data.async_refresh()

    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, loaded_entry)

    assert diagnostics["coordinator"]["last_update_success"] is False


async def test_diagnostics_of_an_entry_that_failed_to_set_up(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    api: FakeLocalApi,
    config_entry: MockConfigEntry,
) -> None:
    api.inverter_data[INVERTER] = ClientConnectionError()
    assert not await hass.config_entries.async_setup(config_entry.entry_id)

    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, config_entry)

    assert diagnostics == ENTRY | {"state": "setup_retry"}
