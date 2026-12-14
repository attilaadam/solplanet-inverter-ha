"""Read-only local integration for the devices of a Solplanet Wi-Fi stick."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntry

from .coordinator import SolplanetConfigEntry, SolplanetCoordinator
from .devices import device_identifiers

PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: SolplanetConfigEntry) -> None:
    """Set up the Wi-Fi stick of a config entry and the devices behind it."""
    coordinator = SolplanetCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(hass: HomeAssistant, entry: SolplanetConfigEntry) -> None:
    """Unload the Wi-Fi stick of a config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: SolplanetConfigEntry, device: DeviceEntry
) -> bool:
    """Allow a device to be deleted once the stick no longer reports it."""
    if entry.state is ConfigEntryState.SETUP_IN_PROGRESS:
        return False
    if entry.state is not ConfigEntryState.LOADED:
        return True
    coordinator = entry.runtime_data
    identifiers = device_identifiers(device)
    if identifiers & coordinator.devices.reported(coordinator.data):
        return False
    coordinator.devices.forget(identifiers)
    hass.config_entries.async_schedule_reload(entry.entry_id)
    return True
