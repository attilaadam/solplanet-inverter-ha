"""Read-only local integration for a Solplanet inverter."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import SolplanetConfigEntry, SolplanetCoordinator
from .device import async_register_inverter

PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: SolplanetConfigEntry) -> None:
    """Set up the inverter of a config entry."""
    coordinator = SolplanetCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    async_register_inverter(hass, entry)
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(hass: HomeAssistant, entry: SolplanetConfigEntry) -> None:
    """Unload the inverter of a config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
