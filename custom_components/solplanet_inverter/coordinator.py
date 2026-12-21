"""Polling coordinator for one Solplanet inverter."""

from __future__ import annotations

from datetime import timedelta
from typing import override

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
    UpdateFailedUnreachable,
)

from .client import SolplanetClient, SolplanetConnectionError, SolplanetError
from .const import CONF_INTERVAL, DEFAULT_INTERVAL, DOMAIN, LOGGER
from .lifetime_counters import LifetimeCounters
from .models import InverterData

type SolplanetConfigEntry = ConfigEntry[SolplanetCoordinator]


class SolplanetCoordinator(DataUpdateCoordinator[InverterData]):
    """Poll the telemetry of the inverter of a config entry at its address."""

    config_entry: SolplanetConfigEntry

    def __init__(self, hass: HomeAssistant, config_entry: SolplanetConfigEntry) -> None:
        """Initialize the coordinator with a client for the entry's host."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN} {config_entry.entry_id}",
            update_interval=timedelta(
                seconds=config_entry.options.get(CONF_INTERVAL, DEFAULT_INTERVAL)
            ),
        )
        self.serial_number = str(config_entry.unique_id)
        self.client = SolplanetClient(async_get_clientsession(hass), config_entry.data[CONF_HOST])
        self._lifetime_counters = LifetimeCounters()

    @override
    async def _async_update_data(self) -> InverterData:
        """Read the telemetry of the inverter."""
        try:
            telemetry = await self.client.get_inverter_data(self.serial_number)
        except SolplanetConnectionError as err:
            raise UpdateFailedUnreachable(
                translation_domain=DOMAIN, translation_key="update_failed"
            ) from err
        except SolplanetError as err:
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="update_failed") from err
        return self._lifetime_counters.without_drops(telemetry)
