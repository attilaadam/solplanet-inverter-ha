"""Fixtures for the Solplanet integration tests."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import pytest
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.solplanet_inverter.const import CONF_INTERVAL, DOMAIN

from .common import HOST, INVERTER, TITLE, FakeDongle

ENTRY_DATA = {CONF_HOST: HOST}


@pytest.fixture
def dongle(aioclient_mock: AiohttpClientMocker) -> FakeDongle:
    """Return a reachable Wi-Fi stick with one inverter."""
    return FakeDongle(aioclient_mock)


@pytest.fixture
def config_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Return a config entry for the inverter of the fake stick, not yet set up."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=1,
        title=TITLE,
        unique_id=INVERTER,
        data=dict(ENTRY_DATA),
        options={CONF_INTERVAL: 60},
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def loaded_entry(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle
) -> MockConfigEntry:
    """Return the config entry after setting it up against the fake stick."""
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry


@pytest.fixture
def poll(hass: HomeAssistant, config_entry: MockConfigEntry) -> Callable[[], Awaitable[None]]:
    """Return a function that polls the stick of the loaded entry once."""

    async def _poll() -> None:
        await config_entry.runtime_data.async_refresh()
        await hass.async_block_till_done()

    return _poll
