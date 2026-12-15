"""Read-only async client for the local JSON API of a Solplanet Wi-Fi stick."""

from __future__ import annotations

import json
from typing import Any, Final

from aiohttp import ClientError, ClientResponseError, ClientSession, ClientTimeout
from yarl import URL

from .models import DongleInfo, InverterData, InverterInfo, InverterList, WlanInfo

_TIMEOUT: Final = ClientTimeout(total=10)

_PORT: Final = 8484

_INFO_PATH: Final = "/getdev.cgi"
_DATA_PATH: Final = "/getdevdata.cgi"
_WLAN_PATH: Final = "/wlanget.cgi"

_DEVICE_INVERTER: Final = 2

_WLAN_INFO_CONNECTION: Final = 2


class SolplanetError(Exception):
    """Base class for all errors raised by the client."""


class SolplanetConnectionError(SolplanetError):
    """The address could not be reached."""


class SolplanetResponseError(SolplanetError):
    """The address answered the request with an HTTP error."""


class SolplanetProtocolError(SolplanetError):
    """The address answered with a payload the client does not understand."""


class SolplanetClient:
    """Typed access to the Wi-Fi stick served at one address."""

    def __init__(self, session: ClientSession, host: str) -> None:
        """Initialize the client for the stick at one host."""
        self._session = session
        try:
            self._base_url = URL.build(scheme="http", host=host.strip("[]"), port=_PORT)
        except ValueError as err:
            raise SolplanetConnectionError("Invalid host") from err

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
