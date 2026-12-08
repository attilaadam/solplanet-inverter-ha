"""Fixtures for the Solplanet integration tests."""

from __future__ import annotations

import pytest
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.solplanet_inverter.const import CONF_INTERVAL, DOMAIN

from .common import HOST, INVERTER, PORT, TITLE, FakeInverter


@pytest.fixture
def inverter(aioclient_mock: AiohttpClientMocker) -> FakeInverter:
    """Return a reachable address that serves one inverter."""
    return FakeInverter(aioclient_mock)


@pytest.fixture
def config_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Return a config entry for the fake inverter, not yet set up."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=1,
        title=TITLE,
        unique_id=INVERTER,
        data={CONF_HOST: HOST, CONF_PORT: PORT},
        options={CONF_INTERVAL: 60},
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def loaded_entry(
    hass: HomeAssistant, config_entry: MockConfigEntry, inverter: FakeInverter
) -> MockConfigEntry:
    """Return the config entry after setting it up against the fake inverter."""
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry
