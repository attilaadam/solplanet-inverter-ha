"""What one poll of a Solplanet inverter returns."""

from __future__ import annotations

from dataclasses import dataclass

from .models import DongleInfo, InverterData, InverterInfo, WlanInfo


@dataclass(frozen=True, slots=True, kw_only=True)
class SolplanetData:
    """The inverter and the Wi-Fi stick that serves it; a part is None while it is not answered."""

    inverter: InverterInfo
    telemetry: InverterData | None = None
    dongle: DongleInfo | None = None
    wlan: WlanInfo | None = None
