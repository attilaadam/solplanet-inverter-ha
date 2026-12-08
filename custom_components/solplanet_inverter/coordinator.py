"""Polling coordinator for one Solplanet inverter."""

from __future__ import annotations

from datetime import timedelta
from typing import override

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import SolplanetClient, SolplanetError, SolplanetMultipleInvertersError
from .const import CONF_INTERVAL, DEFAULT_INTERVAL, DOMAIN, LOGGER
from .models import InverterData, InverterInfo

type SolplanetConfigEntry = ConfigEntry[SolplanetCoordinator]


class SolplanetCoordinator(DataUpdateCoordinator[InverterData]):
    """Identify the inverter once at setup, then poll its telemetry."""

    config_entry: SolplanetConfigEntry
    inverter: InverterInfo

    def __init__(
        self, hass: HomeAssistant, config_entry: SolplanetConfigEntry, client: SolplanetClient
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN} {config_entry.entry_id}",
            update_interval=timedelta(
                seconds=config_entry.options.get(CONF_INTERVAL, DEFAULT_INTERVAL)
            ),
        )
        self.client = client

    @override
    async def _async_setup(self) -> None:
        """Check that the address still serves the inverter that was set up.

        Setup is retried while the address does not answer or reports no
        inverter. It fails for good when the address reports several inverters
        or another one than the entry was created for.
        """
        try:
            inverter = await self.client.get_inverter()
        except SolplanetMultipleInvertersError as err:
            raise ConfigEntryError(
                translation_domain=DOMAIN, translation_key="multiple_inverters"
            ) from err
        except SolplanetError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="identify_failed"
            ) from err
        if inverter.serial_number != self.config_entry.unique_id:
            raise ConfigEntryError(translation_domain=DOMAIN, translation_key="wrong_inverter")
        self.inverter = inverter

    @override
    async def _async_update_data(self) -> InverterData:
        try:
            return await self.client.get_inverter_data(self.inverter.serial_number)
        except SolplanetError as err:
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="update_failed") from err
