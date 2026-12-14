"""Sensors of the devices of a Solplanet Wi-Fi stick."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import partial
from typing import Any, Final, override

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfApparentPower,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfReactivePower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .const import DOMAIN
from .coordinator import SolplanetConfigEntry, SolplanetCoordinator
from .data import SolplanetData
from .devices import battery_identifier
from .entity import SolplanetEntity, entity_unique_id
from .models import (
    BATTERY_COMMUNICATION_STATES,
    BATTERY_STATES,
    BATTERY_WORK_MODES,
    INVERTER_STATES,
    BatteryData,
    BatteryInfo,
    DongleInfo,
    InverterData,
    InverterInfo,
    MeterData,
    WlanInfo,
)

PARALLEL_UPDATES = 0

_MAX_MPPT_INPUTS: Final = 12
_PHASES: Final = 3

type _Source = (
    DongleInfo | WlanInfo | InverterInfo | InverterData | BatteryInfo | BatteryData | MeterData
)
type _SourceFn = Callable[[SolplanetData], _Source | None]


@dataclass(frozen=True, kw_only=True)
class SolplanetSensorEntityDescription(SensorEntityDescription):
    """Describe a sensor that reads one value from its source in a poll."""

    value_fn: Callable[[Any], StateType]


_POWER: Final[dict[str, Any]] = {
    "native_unit_of_measurement": UnitOfPower.WATT,
    "device_class": SensorDeviceClass.POWER,
    "state_class": SensorStateClass.MEASUREMENT,
    "suggested_display_precision": 0,
}
_APPARENT_POWER: Final[dict[str, Any]] = {
    "native_unit_of_measurement": UnitOfApparentPower.VOLT_AMPERE,
    "device_class": SensorDeviceClass.APPARENT_POWER,
    "state_class": SensorStateClass.MEASUREMENT,
    "suggested_display_precision": 0,
}
_REACTIVE_POWER: Final[dict[str, Any]] = {
    "native_unit_of_measurement": UnitOfReactivePower.VOLT_AMPERE_REACTIVE,
    "device_class": SensorDeviceClass.REACTIVE_POWER,
    "state_class": SensorStateClass.MEASUREMENT,
    "suggested_display_precision": 0,
}
_VOLTAGE: Final[dict[str, Any]] = {
    "native_unit_of_measurement": UnitOfElectricPotential.VOLT,
    "device_class": SensorDeviceClass.VOLTAGE,
    "state_class": SensorStateClass.MEASUREMENT,
    "suggested_display_precision": 1,
}
_CURRENT: Final[dict[str, Any]] = {
    "native_unit_of_measurement": UnitOfElectricCurrent.AMPERE,
    "device_class": SensorDeviceClass.CURRENT,
    "state_class": SensorStateClass.MEASUREMENT,
    "suggested_display_precision": 1,
}
_FREQUENCY: Final[dict[str, Any]] = {
    "native_unit_of_measurement": UnitOfFrequency.HERTZ,
    "device_class": SensorDeviceClass.FREQUENCY,
    "state_class": SensorStateClass.MEASUREMENT,
    "suggested_display_precision": 2,
}
_TEMPERATURE: Final[dict[str, Any]] = {
    "native_unit_of_measurement": UnitOfTemperature.CELSIUS,
    "device_class": SensorDeviceClass.TEMPERATURE,
    "state_class": SensorStateClass.MEASUREMENT,
    "suggested_display_precision": 1,
}
_PERCENTAGE: Final[dict[str, Any]] = {
    "native_unit_of_measurement": PERCENTAGE,
    "state_class": SensorStateClass.MEASUREMENT,
    "suggested_display_precision": 0,
}
_ENERGY_RESETTING: Final[dict[str, Any]] = {
    "native_unit_of_measurement": UnitOfEnergy.KILO_WATT_HOUR,
    "device_class": SensorDeviceClass.ENERGY,
    "state_class": SensorStateClass.TOTAL_INCREASING,
    "suggested_display_precision": 1,
}
_ENERGY_LIFETIME: Final[dict[str, Any]] = _ENERGY_RESETTING | {
    "state_class": SensorStateClass.TOTAL
}
_DIAGNOSTIC: Final[dict[str, Any]] = {"entity_category": EntityCategory.DIAGNOSTIC}


def _sensor(
    key: str, kind: dict[str, Any], *, translation_key: str | None = None, **kwargs: Any
) -> SolplanetSensorEntityDescription:
    """Describe a sensor of the attribute of its source that is named like its key."""
    return SolplanetSensorEntityDescription(
        key=key,
        translation_key=translation_key or key,
        value_fn=lambda source: getattr(source, key),
        **kind | kwargs,
    )


def _enum(key: str, options: tuple[str, ...], **kwargs: Any) -> SolplanetSensorEntityDescription:
    """Describe a sensor whose value is one of a fixed set of states."""
    kind = {"device_class": SensorDeviceClass.ENUM, "options": list(options)}
    return _sensor(key, kind, **kwargs)


def _numbered(
    group: str, reading: str, count: int, kind: dict[str, Any]
) -> Iterator[SolplanetSensorEntityDescription]:
    """Describe a sensor for each item of the series ``<group>_<reading>`` of its source."""

    def value_fn(index: int, source: Any) -> StateType:
        values: tuple[StateType, ...] = getattr(source, f"{group}_{reading}")
        return values[index] if index < len(values) else None

    for index in range(count):
        yield SolplanetSensorEntityDescription(
            key=f"{group}_{index + 1}_{reading}",
            translation_key=f"{group}_{reading}",
            translation_placeholders={"number": str(index + 1)},
            value_fn=partial(value_fn, index),
            **kind,
        )


DONGLE_SENSORS: Final = (_sensor("protocol_version", _DIAGNOSTIC),)

WLAN_SENSORS: Final = (
    _sensor("ssid", _DIAGNOSTIC, translation_key="wifi_ssid"),
    _sensor(
        "signal_strength",
        _DIAGNOSTIC,
        translation_key="wifi_signal",
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        state_class=SensorStateClass.MEASUREMENT,
    ),
)

INVERTER_INFO_SENSORS: Final = (
    _sensor("master_firmware", _DIAGNOSTIC),
    _sensor("slave_firmware", _DIAGNOSTIC),
    _sensor("security_firmware", _DIAGNOSTIC),
)

INVERTER_SENSORS: Final = (
    _enum("status", INVERTER_STATES),
    _sensor("error_code", _DIAGNOSTIC),
    _sensor("warning_code", _DIAGNOSTIC),
    _sensor("ac_power", _POWER),
    _sensor("apparent_power", _APPARENT_POWER),
    _sensor("reactive_power", _REACTIVE_POWER),
    _sensor("energy_total", _ENERGY_LIFETIME),
    _sensor("energy_today", _ENERGY_RESETTING),
    SolplanetSensorEntityDescription(
        key="frequency",
        translation_key="frequency",
        value_fn=lambda data: data.grid_frequency,
        **_FREQUENCY,
    ),
    _sensor("temperature", _TEMPERATURE),
    _sensor(
        "power_factor",
        {},
        device_class=SensorDeviceClass.POWER_FACTOR,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    _sensor(
        "working_hours",
        {},
        native_unit_of_measurement=UnitOfTime.HOURS,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=0,
    ),
    *_numbered("phase", "voltage", _PHASES, _VOLTAGE),
    *_numbered("phase", "current", _PHASES, _CURRENT),
    *_numbered("phase", "power", _PHASES, _POWER),
    *_numbered("phase", "reactive_power", _PHASES, _REACTIVE_POWER),
    *_numbered("mppt", "voltage", _MAX_MPPT_INPUTS, _VOLTAGE),
    *_numbered("mppt", "current", _MAX_MPPT_INPUTS, _CURRENT | {"suggested_display_precision": 2}),
    *_numbered("mppt", "power", _MAX_MPPT_INPUTS, _POWER),
)

BATTERY_INFO_SENSORS: Final = (
    _enum("work_mode", BATTERY_WORK_MODES),
    _sensor("charge_limit", _PERCENTAGE),
    _sensor("discharge_limit", _PERCENTAGE),
)

BATTERY_SENSORS: Final = (
    _enum("status", BATTERY_STATES, translation_key="battery_status"),
    _enum("communication_status", BATTERY_COMMUNICATION_STATES, **_DIAGNOSTIC),
    _sensor("state_of_charge", _PERCENTAGE, device_class=SensorDeviceClass.BATTERY),
    _sensor("state_of_health", _PERCENTAGE),
    _sensor("voltage", _VOLTAGE | {"suggested_display_precision": 2}),
    _sensor("current", _CURRENT),
    _sensor("power", _POWER),
    _sensor("temperature", _TEMPERATURE),
    _sensor("charge_current_limit", _CURRENT),
    _sensor("discharge_current_limit", _CURRENT),
    _sensor("energy_charged", _ENERGY_RESETTING),
    _sensor("energy_discharged", _ENERGY_RESETTING),
    _sensor("ac_energy_charged", _ENERGY_RESETTING),
    _sensor("ac_energy_discharged", _ENERGY_RESETTING),
    _sensor("ac_charge_today", _ENERGY_RESETTING),
    _sensor("ac_charge_total", _ENERGY_LIFETIME),
    _sensor("pv_power", _POWER),
    _sensor("pv_energy_today", _ENERGY_RESETTING),
    _sensor("pv_energy_total", _ENERGY_LIFETIME),
    _sensor("eps_voltage", _VOLTAGE),
    _sensor("eps_current", _CURRENT),
    _sensor("eps_frequency", _FREQUENCY),
    _sensor("eps_power", _POWER),
    _sensor("eps_reactive_power", _REACTIVE_POWER),
    _sensor("eps_energy_today", _ENERGY_RESETTING),
    _sensor("eps_energy_total", _ENERGY_LIFETIME),
    *_numbered("eps_phase", "voltage", _PHASES, _VOLTAGE),
    *_numbered("eps_phase", "current", _PHASES, _CURRENT),
    *_numbered("eps_phase", "power", _PHASES, _POWER),
    *_numbered("eps_phase", "reactive_power", _PHASES, _REACTIVE_POWER),
)

METER_SENSORS: Final = (
    _sensor("power", _POWER),
    _sensor("energy_import_today", _ENERGY_RESETTING | {"suggested_display_precision": 2}),
    _sensor("energy_export_today", _ENERGY_RESETTING | {"suggested_display_precision": 2}),
    _sensor("energy_import_total", _ENERGY_LIFETIME),
    _sensor("energy_export_total", _ENERGY_LIFETIME),
)


def _inverter_info(serial_number: str, data: SolplanetData) -> InverterInfo | None:
    """Return the identity of an inverter in a poll."""
    inverter = data.inverters.get(serial_number)
    return inverter.info if inverter else None


def _inverter_data(serial_number: str, data: SolplanetData) -> InverterData | None:
    """Return the telemetry of an inverter in a poll."""
    inverter = data.inverters.get(serial_number)
    return inverter.data if inverter else None


def _battery_info(serial_number: str, data: SolplanetData) -> BatteryInfo | None:
    """Return the identity of the battery of an inverter in a poll."""
    battery = data.batteries.get(serial_number)
    return battery.info if battery else None


def _battery_data(serial_number: str, data: SolplanetData) -> BatteryData | None:
    """Return the telemetry of the battery of an inverter in a poll."""
    battery = data.batteries.get(serial_number)
    return battery.data if battery else None


def _meter_data(data: SolplanetData) -> MeterData | None:
    """Return the telemetry of the energy meter in a poll."""
    return data.meter.data if data.meter else None


def _submeter_data(data: SolplanetData) -> MeterData | None:
    """Return the telemetry of the submeter in a poll."""
    return data.submeter.data if data.submeter else None


type _SensorGroup = tuple[str, tuple[SolplanetSensorEntityDescription, ...], _SourceFn]


def _sensor_groups(coordinator: SolplanetCoordinator) -> Iterator[_SensorGroup]:
    """Yield, for every device of the last poll, its sensors and where they read from."""
    data = coordinator.data
    dongle = coordinator.dongle
    yield dongle.serial_number, DONGLE_SENSORS, lambda _: dongle
    yield dongle.serial_number, WLAN_SENSORS, lambda data: data.wlan
    for serial_number in data.inverters:
        yield serial_number, INVERTER_INFO_SENSORS, partial(_inverter_info, serial_number)
        yield serial_number, INVERTER_SENSORS, partial(_inverter_data, serial_number)
    for serial_number in data.batteries:
        identifier = battery_identifier(serial_number)
        yield identifier, BATTERY_INFO_SENSORS, partial(_battery_info, serial_number)
        yield identifier, BATTERY_SENSORS, partial(_battery_data, serial_number)
    if data.meter is not None:
        yield coordinator.devices.meter_identifier, METER_SENSORS, _meter_data
    if data.submeter is not None:
        yield coordinator.devices.submeter_identifier, METER_SENSORS, _submeter_data


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SolplanetConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors of the devices, now and as later polls report more."""
    coordinator = entry.runtime_data
    entities = er.async_get(hass)
    added: set[str] = set()

    @callback
    def _async_add_new_sensors() -> None:
        sensors: list[SolplanetSensor] = []
        for identifier, descriptions, source_fn in _sensor_groups(coordinator):
            source = source_fn(coordinator.data)
            for description in descriptions:
                unique_id = entity_unique_id(identifier, description)
                if unique_id in added:
                    continue
                is_reported = source is not None and description.value_fn(source) is not None
                is_registered = entities.async_get_entity_id("sensor", DOMAIN, unique_id)
                if is_reported or is_registered:
                    added.add(unique_id)
                    sensors.append(SolplanetSensor(coordinator, identifier, description, source_fn))
        if sensors:
            async_add_entities(sensors)

    _async_add_new_sensors()
    entry.async_on_unload(coordinator.async_add_listener(_async_add_new_sensors))


class SolplanetSensor(SolplanetEntity[_Source], SensorEntity):
    """A sensor backed by the coordinator's latest poll."""

    entity_description: SolplanetSensorEntityDescription

    @property
    @override
    def native_value(self) -> StateType:
        """Return the latest polled value without performing I/O."""
        source = self.source
        return None if source is None else self.entity_description.value_fn(source)
