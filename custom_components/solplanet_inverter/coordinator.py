"""Polling coordinator for one Solplanet inverter."""

from __future__ import annotations

from collections.abc import Awaitable
from datetime import timedelta
from typing import override

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import SolplanetClient, SolplanetConnectionError, SolplanetError
from .const import CONF_INTERVAL, DEFAULT_INTERVAL, DOMAIN, LOGGER
from .data import SolplanetData
from .device import async_register_inverter
from .lifetime_counters import LifetimeCounters
from .models import DongleInfo, InverterData, InverterInfo

type SolplanetConfigEntry = ConfigEntry[SolplanetCoordinator]


class SolplanetCoordinator(DataUpdateCoordinator[SolplanetData]):
    """Poll the inverter of a config entry through the Wi-Fi stick that lists it."""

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
        self._dongle: DongleInfo | None = None
        self._lifetime_counters = LifetimeCounters()

    @override
    async def _async_update_data(self) -> SolplanetData:
        """Poll the stick for the inverter and register what it reports about it."""
        try:
            data = SolplanetData(
                inverter=await self._listed_inverter(),
                telemetry=await self._telemetry(),
                dongle=await self._dongle_once(),
                wlan=await self._none_if_refused(self.client.get_wlan()),
            )
        except SolplanetError as err:
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="update_failed") from err
        async_register_inverter(self.hass, self.config_entry.entry_id, data.inverter)
        return data

    async def _listed_inverter(self) -> InverterInfo:
        """Return the identity of the inverter, which the stick has to list."""
        inverters = await self.client.get_inverters()
        if not inverters:
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="no_inverters")
        if self.serial_number not in inverters:
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="inverter_not_listed")
        return inverters[self.serial_number]

    async def _telemetry(self) -> InverterData | None:
        """Return the telemetry of the inverter, if it answers."""
        telemetry = await self._none_if_refused(self.client.get_inverter_data(self.serial_number))
        return None if telemetry is None else self._lifetime_counters.without_drops(telemetry)

    async def _dongle_once(self) -> DongleInfo | None:
        """Return the identity of the stick, asking for it until it answers once."""
        if self._dongle is None:
            self._dongle = await self._none_if_refused(self.client.get_dongle())
        return self._dongle

    async def _none_if_refused[T](self, request: Awaitable[T]) -> T | None:
        """Return the answer, or None if the stick is reachable but refuses the request."""
        try:
            return await request
        except SolplanetConnectionError:
            raise
        except SolplanetError:
            return None
