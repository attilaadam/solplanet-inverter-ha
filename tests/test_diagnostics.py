"""Tests for the config entry diagnostics."""

from __future__ import annotations

import json

from aiohttp import ClientConnectionError
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.diagnostics import get_diagnostics_for_config_entry
from pytest_homeassistant.typing import ClientSessionGenerator

from .common import HOST, INVERTER, INVERTER_DATA, MODEL, FakeInverter


async def test_diagnostics_report_health_without_site_data(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    inverter: FakeInverter,
    loaded_entry: MockConfigEntry,
) -> None:
    inverter.data[INVERTER] = INVERTER_DATA | {"tmp": 0x8000}
    await loaded_entry.runtime_data.async_refresh()

    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, loaded_entry)

    assert diagnostics == {
        "entry": {"host": "**REDACTED**", "port": 8484},
        "options": {"interval": 60},
        "state": "loaded",
        "coordinator": {
            "last_update_success": True,
            "mppt_inputs": 2,
            "readings_reported": {
                "ac_power": True,
                "energy_total": True,
                "energy_today": True,
                "grid_frequency": True,
                "temperature": False,
                "power_factor": True,
                "working_hours": True,
            },
        },
    }
    exported = json.dumps(diagnostics)
    for secret in (HOST, INVERTER, MODEL, "2040"):
        assert secret not in exported


async def test_diagnostics_after_a_failed_poll(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    inverter: FakeInverter,
    loaded_entry: MockConfigEntry,
) -> None:
    inverter.data[INVERTER] = ClientConnectionError()
    await loaded_entry.runtime_data.async_refresh()

    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, loaded_entry)

    assert diagnostics["coordinator"]["last_update_success"] is False


async def test_diagnostics_of_an_entry_that_failed_to_set_up(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    inverter: FakeInverter,
    config_entry: MockConfigEntry,
) -> None:
    inverter.identity = ClientConnectionError()
    assert not await hass.config_entries.async_setup(config_entry.entry_id)

    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, config_entry)

    assert diagnostics == {
        "entry": {"host": "**REDACTED**", "port": 8484},
        "options": {"interval": 60},
        "state": "setup_retry",
    }
