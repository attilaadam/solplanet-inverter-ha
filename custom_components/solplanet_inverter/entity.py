"""Base entity of a Solplanet inverter."""

from __future__ import annotations

from typing import override

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import SolplanetCoordinator
from .models import InverterData


def entity_unique_id(serial_number: str, description: EntityDescription) -> str:
    """Return the unique ID of an entity of the inverter with the serial number."""
    return f"{serial_number}_{description.key}"


class SolplanetEntity(CoordinatorEntity[SolplanetCoordinator]):
    """An entity of the inverter that reads the telemetry of the coordinator's latest poll."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SolplanetCoordinator,
        description: EntityDescription,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = entity_unique_id(coordinator.serial_number, description)
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, coordinator.serial_number)})

    @property
    def telemetry(self) -> InverterData | None:
        """Return the telemetry of the latest poll, which is None while it is not answered."""
        return self.coordinator.data.telemetry

    @property
    @override
    def available(self) -> bool:
        """Return whether the latest poll succeeded and has telemetry."""
        return super().available and self.telemetry is not None
