"""Fixtures for the Solplanet integration tests."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import pytest
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_SSL, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.solplanet_inverter import coordinator
from custom_components.solplanet_inverter.const import CONF_INTERVAL, DOMAIN

from .common import DONGLE, HOST, PORT, TITLE, FakeDongle

ENTRY_DATA = {CONF_HOST: HOST, CONF_PORT: PORT, CONF_SSL: False, CONF_VERIFY_SSL: False}


@pytest.fixture
def dongle(aioclient_mock: AiohttpClientMocker) -> FakeDongle:
    """Return a reachable Wi-Fi stick with one inverter."""
    return FakeDongle(aioclient_mock)


@pytest.fixture
def config_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Return a config entry for the fake stick, not yet set up."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=1,
        title=TITLE,
        unique_id=DONGLE,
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


@pytest.fixture
def discover_always(monkeypatch: pytest.MonkeyPatch) -> None:
    """Look for batteries and meters in every poll, not only every ten minutes."""
    monkeypatch.setattr(coordinator, "DISCOVERY_INTERVAL", coordinator.timedelta(0))
