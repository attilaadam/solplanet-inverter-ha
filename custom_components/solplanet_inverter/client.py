"""Read-only async client for the local JSON API of a Solplanet Wi-Fi stick."""

from __future__ import annotations

import json
from typing import Any, Final

from aiohttp import ClientError, ClientResponseError, ClientSession, ClientTimeout
from yarl import URL

from .models import (
    BatteryData,
    BatteryInfo,
    DongleInfo,
    InverterData,
    InverterInfo,
    InverterList,
    MeterData,
    MeterInfo,
    WlanInfo,
)

_TIMEOUT: Final = ClientTimeout(total=10)

_INFO_PATH: Final = "/getdev.cgi"
_DATA_PATH: Final = "/getdevdata.cgi"
_WLAN_PATH: Final = "/wlanget.cgi"

_DEVICE_INVERTER: Final = 2
_DEVICE_METER: Final = 3
_DEVICE_BATTERY: Final = 4

_WLAN_INFO_CONNECTION: Final = 2


class SolplanetError(Exception):
    """Base class for all errors raised by the client."""


class SolplanetConnectionError(SolplanetError):
    """The address could not be reached."""


class SolplanetResponseError(SolplanetError):
    """The address answered the request with an HTTP error."""


class SolplanetProtocolError(SolplanetError):
    """The address answered with a payload the client does not understand."""


def _serial(serial_number: str | None) -> dict[str, str]:
    """Return the query parameter that names an inverter, if one is given."""
    return {} if serial_number is None else {"sn": serial_number}


class SolplanetClient:
    """Typed access to the Wi-Fi stick served at one address."""

    def __init__(
        self, session: ClientSession, host: str, port: int, *, use_https: bool = False
    ) -> None:
        """Initialize the client for one address."""
        self._session = session
        try:
            self._base_url = URL.build(
                scheme="https" if use_https else "http", host=host.strip("[]"), port=port
            )
        except ValueError as err:
            raise SolplanetConnectionError("Invalid host or port") from err

    async def get_dongle(self) -> DongleInfo:
        """Return the identity of the Wi-Fi stick."""
        dongle = DongleInfo.from_payload(await self._get(_INFO_PATH))
        if dongle is None:
            raise SolplanetProtocolError("The Wi-Fi stick reports no serial number")
        return dongle

    async def get_wlan(self) -> WlanInfo:
        """Return the wireless network the Wi-Fi stick is connected to."""
        return WlanInfo.from_payload(await self._get(_WLAN_PATH, info=_WLAN_INFO_CONNECTION))

    async def get_inverters(self) -> dict[str, InverterInfo]:
        """Return the identity of every inverter of the stick by serial number."""
        inverter_list = InverterList.from_payload(
            await self._get(_INFO_PATH, device=_DEVICE_INVERTER)
        )
        if inverter_list is None:
            raise SolplanetProtocolError("Inverter identity has no inverter list")
        return inverter_list.inverters

    async def get_inverter_data(self, serial_number: str) -> InverterData:
        """Return live telemetry of an inverter."""
        return InverterData.from_payload(
            await self._get(_DATA_PATH, device=_DEVICE_INVERTER, sn=serial_number)
        )

    async def get_battery_info(self, serial_number: str) -> BatteryInfo:
        """Return the identity of the battery of an inverter."""
        return BatteryInfo.from_payload(
            await self._get(_INFO_PATH, device=_DEVICE_BATTERY, sn=serial_number)
        )

    async def get_battery_data(self, serial_number: str) -> BatteryData:
        """Return live telemetry of the battery of an inverter."""
        return BatteryData.from_payload(
            await self._get(_DATA_PATH, device=_DEVICE_BATTERY, sn=serial_number)
        )

    async def get_meter_info(self) -> MeterInfo:
        """Return the identity of the energy meter and of the submeter."""
        return MeterInfo.from_payload(await self._get(_INFO_PATH, device=_DEVICE_METER))

    async def get_meter_data(self, serial_number: str | None = None) -> MeterData:
        """Return live telemetry of the energy meter."""
        return MeterData.from_payload(
            await self._get(_DATA_PATH, device=_DEVICE_METER, **_serial(serial_number))
        )

    async def get_submeter_data(self, serial_number: str | None = None) -> MeterData:
        """Return live telemetry of the submeter."""
        return MeterData.from_payload(
            await self._get(_DATA_PATH, device=_DEVICE_METER, submeter=1, **_serial(serial_number))
        )

    async def _get(self, path: str, **query: str | int) -> dict[str, Any]:
        """Fetch one endpoint and return its JSON object."""
        url = self._base_url.with_path(path).with_query(query)
        try:
            async with self._session.get(url, timeout=_TIMEOUT) as response:
                response.raise_for_status()
                body = await response.read()
        except ClientResponseError as err:
            raise SolplanetResponseError(f"Request failed: HTTP {err.status}") from err
        except (ClientError, TimeoutError) as err:
            raise SolplanetConnectionError(f"Request failed: {type(err).__name__}") from err
        try:
            payload = json.loads(body.decode("utf-8", "replace"), strict=False)
        except (ValueError, RecursionError) as err:
            raise SolplanetProtocolError("Response is not valid JSON") from err
        if not isinstance(payload, dict):
            raise SolplanetProtocolError("Response is not a JSON object")
        return payload
