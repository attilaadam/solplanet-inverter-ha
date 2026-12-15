"""Sensors of a Solplanet inverter and of the Wi-Fi stick that serves it."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import partial
from operator import attrgetter
from typing import Any, Final, override

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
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
from .coordinator import SolplanetConfigEntry
from .data import SolplanetData
from .entity import SolplanetEntity, entity_unique_id
from .models import INVERTER_STATES, DongleInfo, InverterData, InverterInfo, WlanInfo

PARALLEL_UPDATES = 0

_MAX_MPPT_INPUTS: Final = 12
_PHASES: Final = 3

type _Source = DongleInfo | WlanInfo | InverterInfo | InverterData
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
    key: str,
    kind: dict[str, Any],
    *,
    attribute: str | None = None,
    translation_key: str | None = None,
    **kwargs: Any,
) -> SolplanetSensorEntityDescription:
    """Describe a sensor of an attribute of its source, which is named like its key if not given."""
    return SolplanetSensorEntityDescription(
        key=key,
        translation_key=translation_key or key,
        value_fn=attrgetter(attribute or key),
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


DONGLE_SENSORS: Final = (
    _sensor("dongle_serial_number", _DIAGNOSTIC, attribute="serial_number"),
    _sensor("dongle_model", _DIAGNOSTIC, attribute="model"),
    _sensor("dongle_software_version", _DIAGNOSTIC, attribute="software_version"),
    _sensor("dongle_hardware_version", _DIAGNOSTIC, attribute="hardware_version"),
    _sensor("protocol_version", _DIAGNOSTIC),
)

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
    _sensor("frequency", _FREQUENCY, attribute="grid_frequency"),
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

type _SensorGroup = tuple[tuple[SolplanetSensorEntityDescription, ...], _SourceFn]

SENSOR_GROUPS: Final[tuple[_SensorGroup, ...]] = (
    (INVERTER_INFO_SENSORS, attrgetter("inverter")),
    (INVERTER_SENSORS, attrgetter("telemetry")),
    (DONGLE_SENSORS, attrgetter("dongle")),
    (WLAN_SENSORS, attrgetter("wlan")),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SolplanetConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors of the inverter, now and as later polls report more."""
    coordinator = entry.runtime_data
    entities = er.async_get(hass)
    added: set[str] = set()

    @callback
    def _async_add_new_sensors() -> None:
        sensors: list[SolplanetSensor] = []
        for descriptions, source_fn in SENSOR_GROUPS:
            source = source_fn(coordinator.data)
            for description in descriptions:
                unique_id = entity_unique_id(coordinator.serial_number, description)
                if unique_id in added:
                    continue
                is_reported = source is not None and description.value_fn(source) is not None
                is_registered = entities.async_get_entity_id("sensor", DOMAIN, unique_id)
                if is_reported or is_registered:
                    added.add(unique_id)
                    sensors.append(SolplanetSensor(coordinator, description, source_fn))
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
