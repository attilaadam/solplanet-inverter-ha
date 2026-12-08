"""Base entity of the Solplanet inverter."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import SolplanetCoordinator


class SolplanetEntity(CoordinatorEntity[SolplanetCoordinator]):
    """An entity of the inverter that reads the coordinator's latest poll.

    The serial number of the inverter identifies its device and prefixes the
    unique IDs of its entities, so neither may change between releases.
    """

    _attr_has_entity_name = True

    def __init__(self, coordinator: SolplanetCoordinator, description: EntityDescription) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        inverter = coordinator.inverter
        self.entity_description = description
        self._attr_unique_id = f"{inverter.serial_number}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, inverter.serial_number)},
            manufacturer=MANUFACTURER,
            model=inverter.model,
            name=inverter.model,
            serial_number=inverter.serial_number,
            sw_version=inverter.software_version,
            translation_key=None if inverter.model else "inverter",
        )
