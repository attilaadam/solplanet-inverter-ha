"""What one poll of a Solplanet Wi-Fi stick returns."""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import (
    BatteryData,
    BatteryInfo,
    InverterData,
    InverterInfo,
    MeterData,
    MeterInfo,
    WlanInfo,
)


@dataclass(frozen=True, slots=True, kw_only=True)
class InverterState:
    """An inverter the stick lists; its telemetry is None while it does not answer."""

    info: InverterInfo
    data: InverterData | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class BatteryState:
    """The battery of an inverter; a part is None while it is not answered."""

    info: BatteryInfo | None = None
    data: BatteryData | None = None

    @property
    def is_present(self) -> bool:
        """Return whether the telemetry shows that a battery is connected."""
        return self.data is not None and self.data.is_present


@dataclass(frozen=True, slots=True, kw_only=True)
class MeterState:
    """An energy meter or submeter; its telemetry is None while it does not answer."""

    info: MeterInfo | None = None
    data: MeterData | None = None

    @property
    def is_reporting(self) -> bool:
        """Return whether the telemetry shows that the meter measures anything."""
        return self.data is not None and self.data.is_reporting


@dataclass(frozen=True, slots=True, kw_only=True)
class SolplanetData:
    """Everything one poll of the stick returned."""

    wlan: WlanInfo | None = None
    inverters: dict[str, InverterState] = field(default_factory=dict)
    batteries: dict[str, BatteryState] = field(default_factory=dict)
    meter: MeterState | None = None
    submeter: MeterState | None = None
