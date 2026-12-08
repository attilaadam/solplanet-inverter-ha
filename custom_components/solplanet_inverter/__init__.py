"""Read-only local integration for one Solplanet inverter."""

from __future__ import annotations

from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import SolplanetClient
from .coordinator import SolplanetConfigEntry, SolplanetCoordinator

PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: SolplanetConfigEntry) -> None:
    """Set up the inverter of a config entry."""
    client = SolplanetClient(
        async_get_clientsession(hass), entry.data[CONF_HOST], entry.data[CONF_PORT]
    )
    coordinator = SolplanetCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(hass: HomeAssistant, entry: SolplanetConfigEntry) -> None:
    """Unload the inverter of a config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
