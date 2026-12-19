"""What one poll of a Solplanet inverter returns."""

from __future__ import annotations

from dataclasses import dataclass

from .models import InverterData, InverterInfo


@dataclass(frozen=True, slots=True, kw_only=True)
class SolplanetData:
    """The identity of the inverter and its telemetry, which is None while it is not answered."""

    inverter: InverterInfo
    telemetry: InverterData | None = None
