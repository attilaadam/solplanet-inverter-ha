"""Base entity of the devices of a Solplanet Wi-Fi stick."""

from __future__ import annotations

from collections.abc import Callable
from typing import override

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import SolplanetCoordinator
from .data import SolplanetData


def entity_unique_id(device_identifier: str, description: EntityDescription) -> str:
    """Return the unique ID of an entity of a device."""
    return f"{device_identifier}_{description.key}"


class SolplanetEntity[SourceT](CoordinatorEntity[SolplanetCoordinator]):
    """An entity that reads one part of the coordinator's latest poll."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SolplanetCoordinator,
        device_identifier: str,
        description: EntityDescription,
        source_fn: Callable[[SolplanetData], SourceT | None],
    ) -> None:
        """Initialize the entity of a device."""
        super().__init__(coordinator)
        self.entity_description = description
        self._source_fn = source_fn
        self._attr_unique_id = entity_unique_id(device_identifier, description)
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, device_identifier)})

    @property
    def source(self) -> SourceT | None:
        """Return the part of the latest poll that the entity reads."""
        return self._source_fn(self.coordinator.data)

    @property
    @override
    def available(self) -> bool:
        """Return whether the latest poll succeeded and has the entity's source."""
        return super().available and self.source is not None
