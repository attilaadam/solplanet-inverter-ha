"""The devices of one Solplanet Wi-Fi stick in the device registry."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .const import DOMAIN, MANUFACTURER
from .data import SolplanetData
from .models import BatteryInfo, DongleInfo, InverterInfo, MeterInfo


def battery_identifier(inverter_serial_number: str) -> str:
    """Return the device identifier of the battery of an inverter."""
    return f"{inverter_serial_number}_battery"


def meter_identifier(dongle_serial_number: str) -> str:
    """Return the device identifier of the energy meter of a stick."""
    return f"{dongle_serial_number}_meter"


def submeter_identifier(dongle_serial_number: str) -> str:
    """Return the device identifier of the submeter of a stick."""
    return f"{dongle_serial_number}_submeter"


def device_identifiers(device: dr.DeviceEntry) -> set[str]:
    """Return the identifiers this integration gave a device."""
    return {identifier for domain, identifier in device.identifiers if domain == DOMAIN}


class SolplanetDevices:
    """Registers the devices of a stick and knows which of them were found to exist."""

    def __init__(self, hass: HomeAssistant, config_entry_id: str, dongle: DongleInfo) -> None:
        """Load the devices the entry already has and register the stick."""
        self._registry = dr.async_get(hass)
        self._config_entry_id = config_entry_id
        self._dongle_serial_number = dongle.serial_number
        self._last_battery_info: dict[str, BatteryInfo] = {}
        self._known = {
            identifier
            for device in dr.async_entries_for_config_entry(self._registry, config_entry_id)
            for identifier in device_identifiers(device)
        }
        self._dongle_device_id = self._registry.async_get_or_create(
            config_entry_id=config_entry_id,
            identifiers={(DOMAIN, dongle.serial_number)},
            manufacturer=dongle.manufacturer or MANUFACTURER,
            model=dongle.model,
            translation_key="dongle",
            serial_number=dongle.serial_number,
            sw_version=dongle.software_version,
            hw_version=dongle.hardware_version,
        ).id

    @property
    def meter_identifier(self) -> str:
        """Return the device identifier of the energy meter of the stick."""
        return meter_identifier(self._dongle_serial_number)

    @property
    def submeter_identifier(self) -> str:
        """Return the device identifier of the submeter of the stick."""
        return submeter_identifier(self._dongle_serial_number)

    def is_known(self, identifier: str) -> bool:
        """Tell whether a device was found to exist, now or before."""
        return identifier in self._known

    def mark_known(self, identifier: str) -> None:
        """Remember that a device was found to exist."""
        self._known.add(identifier)

    def forget(self, identifiers: set[str]) -> None:
        """Forget devices the user deleted, so that a running poll does not register them again."""
        self._known -= identifiers

    def reported(self, data: SolplanetData) -> set[str]:
        """Return the identifiers of the devices a poll shows to exist."""
        reported = {self._dongle_serial_number, *data.inverters}
        reported.update(
            battery_identifier(serial_number)
            for serial_number, battery in data.batteries.items()
            if battery.is_present
        )
        if data.meter is not None and data.meter.is_reporting:
            reported.add(self.meter_identifier)
        if data.submeter is not None and data.submeter.is_reporting:
            reported.add(self.submeter_identifier)
        return reported

    def register(self, data: SolplanetData) -> None:
        """Register the devices of a poll, so that their entities can refer to them."""
        for serial_number, inverter in data.inverters.items():
            inverter_device_id = self._register_inverter(inverter.info)
            battery = data.batteries.get(serial_number)
            if battery is not None and self.is_known(battery_identifier(serial_number)):
                self._register_battery(serial_number, battery.info, inverter_device_id)
        if data.meter is not None and self.is_known(self.meter_identifier):
            self._register_meter(data.meter.info or MeterInfo())
        if data.submeter is not None and self.is_known(self.submeter_identifier):
            self._register_submeter(data.submeter.info or MeterInfo())

    def _register_inverter(self, info: InverterInfo) -> str:
        """Register an inverter under the stick and return its device ID."""
        return self._registry.async_get_or_create(
            config_entry_id=self._config_entry_id,
            identifiers={(DOMAIN, info.serial_number)},
            manufacturer=MANUFACTURER,
            model=info.model,
            translation_key="inverter_model" if info.model else "inverter",
            translation_placeholders={"model": info.model} if info.model else None,
            serial_number=info.serial_number,
            sw_version=info.firmware,
            via_device_id=self._dongle_device_id,
        ).id

    def _register_battery(
        self, inverter_serial_number: str, info: BatteryInfo | None, inverter_device_id: str
    ) -> None:
        """Register a battery under its inverter, with its last known identity."""
        if info is not None:
            self._last_battery_info[inverter_serial_number] = info
        last_info = self._last_battery_info.get(inverter_serial_number, BatteryInfo())
        self._registry.async_get_or_create(
            config_entry_id=self._config_entry_id,
            identifiers={(DOMAIN, battery_identifier(inverter_serial_number))},
            manufacturer=last_info.manufacturer or MANUFACTURER,
            model=last_info.model,
            translation_key="battery",
            serial_number=last_info.serial_number,
            sw_version=last_info.software_version,
            hw_version=last_info.hardware_version,
            via_device_id=inverter_device_id,
        )

    def _register_meter(self, info: MeterInfo) -> None:
        """Register the energy meter under the stick."""
        self._registry.async_get_or_create(
            config_entry_id=self._config_entry_id,
            identifiers={(DOMAIN, self.meter_identifier)},
            manufacturer=info.manufacturer or MANUFACTURER,
            model=info.model,
            translation_key="meter",
            serial_number=info.serial_number,
            via_device_id=self._dongle_device_id,
        )

    def _register_submeter(self, info: MeterInfo) -> None:
        """Register the submeter under the stick."""
        self._registry.async_get_or_create(
            config_entry_id=self._config_entry_id,
            identifiers={(DOMAIN, self.submeter_identifier)},
            manufacturer=info.submeter_manufacturer or MANUFACTURER,
            model=info.submeter_model,
            translation_key="submeter",
            serial_number=info.submeter_serial_number,
            via_device_id=self._dongle_device_id,
        )
