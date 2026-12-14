"""Polling coordinator for the devices of one Solplanet Wi-Fi stick."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Final, override

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .client import SolplanetConnectionError, SolplanetError
from .connection import Connection
from .const import CONF_INTERVAL, DEFAULT_INTERVAL, DOMAIN, LOGGER
from .data import BatteryState, InverterState, MeterState, SolplanetData
from .devices import SolplanetDevices, battery_identifier
from .lifetime_counters import LifetimeCounters
from .models import DongleInfo, InverterData, InverterInfo, MeterData, MeterInfo

type SolplanetConfigEntry = ConfigEntry[SolplanetCoordinator]

DISCOVERY_INTERVAL: Final = timedelta(minutes=10)


class SolplanetCoordinator(DataUpdateCoordinator[SolplanetData]):
    """Identify the stick at setup, then poll the devices behind it."""

    config_entry: SolplanetConfigEntry
    dongle: DongleInfo
    devices: SolplanetDevices

    def __init__(self, hass: HomeAssistant, config_entry: SolplanetConfigEntry) -> None:
        """Initialize the coordinator with a client for the entry's connection."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN} {config_entry.entry_id}",
            update_interval=timedelta(
                seconds=config_entry.options.get(CONF_INTERVAL, DEFAULT_INTERVAL)
            ),
        )
        self.client = Connection.from_entry_data(config_entry.data).create_client(hass)
        self._lifetime_counters = LifetimeCounters()
        self._last_meter_info: MeterInfo | None = None
        self._reporting_meter_serials: dict[str, str | None] = {}
        self._next_discovery: datetime | None = None

    @override
    async def _async_setup(self) -> None:
        """Check that the address still serves the stick that was set up."""
        try:
            dongle = await self.client.get_dongle()
        except SolplanetError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="identify_failed"
            ) from err
        if dongle.serial_number != self.config_entry.unique_id:
            raise ConfigEntryError(translation_domain=DOMAIN, translation_key="wrong_device")
        self.dongle = dongle
        self.devices = SolplanetDevices(self.hass, self.config_entry.entry_id, dongle)

    @override
    async def _async_update_data(self) -> SolplanetData:
        """Poll the stick and register the devices it reports."""
        try:
            wlan = await self._none_if_refused(self.client.get_wlan())
            inverters = await self.client.get_inverters()
            now = dt_util.utcnow()
            discover = self._is_discovery_due(now, inverters)
            first_inverter = next(iter(inverters), None)
            data = SolplanetData(
                wlan=wlan,
                inverters={
                    serial_number: InverterState(
                        info=info, data=await self._inverter_data(serial_number)
                    )
                    for serial_number, info in inverters.items()
                },
                batteries={
                    serial_number: battery
                    for serial_number in inverters
                    if (battery := await self._battery(serial_number, discover)) is not None
                },
                meter=await self._meter(discover, first_inverter),
                submeter=await self._submeter(discover, first_inverter),
            )
        except SolplanetError as err:
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="update_failed") from err
        if discover:
            self._next_discovery = now + DISCOVERY_INTERVAL
        self.devices.register(data)
        return data

    def _is_discovery_due(self, now: datetime, inverters: dict[str, InverterInfo]) -> bool:
        """Tell whether this poll looks for batteries and meters that are not yet known."""
        if self._next_discovery is None or now >= self._next_discovery:
            return True
        return self._has_new_inverter(inverters)

    def _has_new_inverter(self, inverters: dict[str, InverterInfo]) -> bool:
        """Tell whether the stick lists an inverter that the last poll did not have."""
        return not inverters.keys() <= self.data.inverters.keys()

    async def _none_if_refused[T](self, request: Awaitable[T]) -> T | None:
        """Return the answer, or None if the stick is reachable but refuses the request."""
        try:
            return await request
        except SolplanetConnectionError:
            raise
        except SolplanetError:
            return None

    async def _inverter_data(self, serial_number: str) -> InverterData | None:
        """Return the telemetry of an inverter, if it answers."""
        data = await self._none_if_refused(self.client.get_inverter_data(serial_number))
        return None if data is None else self._lifetime_counters.without_drops(serial_number, data)

    async def _battery(self, serial_number: str, discover: bool) -> BatteryState | None:
        """Return the battery of an inverter, if it has or turns out to have one."""
        identifier = battery_identifier(serial_number)
        known = self.devices.is_known(identifier)
        if not known and not discover:
            return None
        data = await self._none_if_refused(self.client.get_battery_data(serial_number))
        if not known:
            if data is None or not data.is_present:
                return None
            self.devices.mark_known(identifier)
        return BatteryState(
            info=await self._none_if_refused(self.client.get_battery_info(serial_number)),
            data=None if data is None else self._lifetime_counters.without_drops(identifier, data),
        )

    async def _meter(self, discover: bool, inverter: str | None) -> MeterState | None:
        """Return the energy meter, if the stick has or turns out to have one."""
        if discover:
            self._last_meter_info = (
                await self._none_if_refused(self.client.get_meter_info()) or self._last_meter_info
            )
        return await self._meter_state(
            self.devices.meter_identifier, discover, inverter, self.client.get_meter_data
        )

    async def _submeter(self, discover: bool, inverter: str | None) -> MeterState | None:
        """Return the submeter, if the stick has or turns out to have one."""
        enabled = self._last_meter_info is not None and self._last_meter_info.submeter_enabled
        return await self._meter_state(
            self.devices.submeter_identifier,
            discover and enabled,
            inverter,
            self.client.get_submeter_data,
        )

    async def _meter_state(
        self,
        identifier: str,
        discover: bool,
        inverter: str | None,
        request: Callable[[str | None], Awaitable[MeterData]],
    ) -> MeterState | None:
        """Return a meter that is known, or that a discovery shows to measure."""
        known = self.devices.is_known(identifier)
        if not known and not discover:
            return None
        data = await self._meter_data(identifier, inverter, request)
        if not known:
            if data is None or not data.is_reporting:
                return None
            self.devices.mark_known(identifier)
        return MeterState(
            info=self._last_meter_info,
            data=None if data is None else self._lifetime_counters.without_drops(identifier, data),
        )

    async def _meter_data(
        self,
        identifier: str,
        inverter: str | None,
        request: Callable[[str | None], Awaitable[MeterData]],
    ) -> MeterData | None:
        """Return meter telemetry from the request variant that reports."""
        data: MeterData | None = None
        for serial_number in self._meter_request_serials(identifier, inverter):
            answer = await self._none_if_refused(request(serial_number))
            if answer is None:
                continue
            data = answer
            if answer.is_reporting:
                self._reporting_meter_serials[identifier] = serial_number
                break
        return data

    def _meter_request_serials(self, identifier: str, inverter: str | None) -> list[str | None]:
        """Return the inverter serials to try in a meter request, None meaning without one."""
        candidates: list[str | None] = [None] if inverter is None else [None, inverter]
        if identifier not in self._reporting_meter_serials:
            return candidates
        last_reporting = self._reporting_meter_serials.pop(identifier)
        return [last_reporting] if last_reporting in candidates else candidates
