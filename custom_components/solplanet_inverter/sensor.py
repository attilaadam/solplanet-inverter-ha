"""Sensors of the Solplanet inverter."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, override

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .coordinator import SolplanetConfigEntry
from .entity import SolplanetEntity
from .models import InverterData

PARALLEL_UPDATES = 0

_MAX_MPPT_INPUTS: Final = 3


@dataclass(frozen=True, kw_only=True)
class SolplanetSensorEntityDescription(SensorEntityDescription):
    """Describe a sensor that reads one value from the inverter's telemetry."""

    value_fn: Callable[[InverterData], StateType]
    exists_fn: Callable[[InverterData], bool] | None = None


def _mppt_power_description(index: int) -> SolplanetSensorEntityDescription:
    number = index + 1
    return SolplanetSensorEntityDescription(
        key=f"mppt_{number}_power",
        translation_key="mppt_power",
        translation_placeholders={"number": str(number)},
        value_fn=lambda data: data.mppt_power[index] if index < len(data.mppt_power) else None,
        exists_fn=lambda data: index < len(data.mppt_power),
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
    )


INVERTER_SENSORS: Final[tuple[SolplanetSensorEntityDescription, ...]] = (
    SolplanetSensorEntityDescription(
        key="ac_power",
        translation_key="ac_power",
        value_fn=lambda data: data.ac_power,
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
    ),
    SolplanetSensorEntityDescription(
        key="energy_total",
        translation_key="energy_total",
        value_fn=lambda data: data.energy_total,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=1,
    ),
    SolplanetSensorEntityDescription(
        key="energy_today",
        translation_key="energy_today",
        value_fn=lambda data: data.energy_today,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
    ),
    SolplanetSensorEntityDescription(
        key="frequency",
        translation_key="frequency",
        value_fn=lambda data: data.grid_frequency,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        device_class=SensorDeviceClass.FREQUENCY,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    SolplanetSensorEntityDescription(
        key="temperature",
        translation_key="temperature",
        value_fn=lambda data: data.temperature,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    ),
    SolplanetSensorEntityDescription(
        key="power_factor",
        translation_key="power_factor",
        value_fn=lambda data: data.power_factor,
        device_class=SensorDeviceClass.POWER_FACTOR,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    SolplanetSensorEntityDescription(
        key="working_hours",
        translation_key="working_hours",
        value_fn=lambda data: data.working_hours,
        native_unit_of_measurement=UnitOfTime.HOURS,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=0,
    ),
    *(_mppt_power_description(index) for index in range(_MAX_MPPT_INPUTS)),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SolplanetConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors of the inverter, and those of MPPT inputs reported later."""
    coordinator = entry.runtime_data
    added: set[str] = set()

    @callback
    def _async_add_new_sensors() -> None:
        sensors = [
            SolplanetSensor(coordinator, description)
            for description in INVERTER_SENSORS
            if description.key not in added
            and (description.exists_fn is None or description.exists_fn(coordinator.data))
        ]
        added.update(sensor.entity_description.key for sensor in sensors)
        if sensors:
            async_add_entities(sensors)

    _async_add_new_sensors()
    entry.async_on_unload(coordinator.async_add_listener(_async_add_new_sensors))


class SolplanetSensor(SolplanetEntity, SensorEntity):
    """A sensor backed by the coordinator's latest poll of the inverter."""

    entity_description: SolplanetSensorEntityDescription

    @property
    @override
    def native_value(self) -> StateType:
        """Return the latest polled value without performing I/O."""
        return self.entity_description.value_fn(self.coordinator.data)
