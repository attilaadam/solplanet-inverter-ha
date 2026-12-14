"""Lifetime counters of the devices of a Solplanet Wi-Fi stick across polls."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from .models import BatteryData, InverterData, MeterData, Number


class LifetimeCounters:
    """Remembers which lifetime counters have counted, to tell a drop to zero from a start."""

    def __init__(self) -> None:
        """Initialize with no counter seen."""
        self._last_values: dict[tuple[str, str], Number] = {}

    def without_drops[T: (InverterData, BatteryData, MeterData)](
        self, device_identifier: str, data: T
    ) -> T:
        """Return the telemetry without lifetime counters that fell back to zero."""
        dropped: dict[str, Any] = {}
        for name in data.LIFETIME_COUNTERS:
            value: Number | None = getattr(data, name)
            if value is None:
                continue
            if value > 0:
                self._last_values[device_identifier, name] = value
            elif (device_identifier, name) in self._last_values:
                dropped[name] = None
        return replace(data, **dropped) if dropped else data
