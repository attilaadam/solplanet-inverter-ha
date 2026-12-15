"""Lifetime counters of a Solplanet inverter across polls."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from .models import InverterData, Number


class LifetimeCounters:
    """Remembers which lifetime counters have counted, to tell a drop to zero from a start."""

    def __init__(self) -> None:
        """Initialize with no counter seen."""
        self._last_values: dict[str, Number] = {}

    def without_drops(self, telemetry: InverterData) -> InverterData:
        """Return the telemetry without lifetime counters that fell back to zero."""
        dropped: dict[str, Any] = {}
        for name in telemetry.LIFETIME_COUNTERS:
            value: Number | None = getattr(telemetry, name)
            if value is None:
                continue
            if value > 0:
                self._last_values[name] = value
            elif name in self._last_values:
                dropped[name] = None
        return replace(telemetry, **dropped) if dropped else telemetry
