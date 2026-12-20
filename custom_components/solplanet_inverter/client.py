"""Read-only async client for the local JSON API of a Solplanet inverter."""

from __future__ import annotations

import json
from typing import Any, Final

from aiohttp import ClientError, ClientResponseError, ClientSession, ClientTimeout
from yarl import URL

from .models import InverterData, InverterInfo, InverterList

_TIMEOUT: Final = ClientTimeout(total=10)

_PORT: Final = 8484

_INVERTERS_PATH: Final = "/getdev.cgi"
_TELEMETRY_PATH: Final = "/getdevdata.cgi"
_INVERTER_DEVICE: Final = 2


class SolplanetError(Exception):
    """Base class for all errors raised by the client."""


class SolplanetConnectionError(SolplanetError):
    """The address could not be reached."""


class SolplanetResponseError(SolplanetError):
    """The address answered the request with an HTTP error."""


class SolplanetProtocolError(SolplanetError):
    """The address answered with a payload the client does not understand."""


class SolplanetClient:
    """Typed access to the local API served at one address."""

    def __init__(self, session: ClientSession, host: str) -> None:
        """Initialize the client for the API at one host."""
        self._session = session
        try:
            self._base_url = URL.build(scheme="http", host=host.strip("[]"), port=_PORT)
        except ValueError:
            raise SolplanetConnectionError("Invalid host") from None

    async def get_inverters(self) -> dict[str, InverterInfo]:
        """Return the identity of every inverter reported at the address by serial number."""
        inverter_list = InverterList.from_payload(await self._get(_INVERTERS_PATH))
        if inverter_list is None:
            raise SolplanetProtocolError("Inverter identity has no inverter list")
        return inverter_list.inverters

    async def get_inverter_data(self, serial_number: str) -> InverterData:
        """Return live telemetry of an inverter."""
        payload = await self._get(_TELEMETRY_PATH, sn=serial_number)
        if not InverterData.is_in(payload):
            raise SolplanetProtocolError("Response has no telemetry")
        return InverterData.from_payload(payload)

    async def _get(self, path: str, **query: str) -> dict[str, Any]:
        """Fetch one inverter endpoint and return its JSON object."""
        url = self._base_url.with_path(path).with_query(device=_INVERTER_DEVICE, **query)
        try:
            async with self._session.get(url, timeout=_TIMEOUT) as response:
                response.raise_for_status()
                body = await response.read()
        except ClientResponseError as err:
            raise SolplanetResponseError(f"Request failed: HTTP {err.status}") from None
        except (ClientError, TimeoutError) as err:
            raise SolplanetConnectionError(f"Request failed: {type(err).__name__}") from None
        try:
            payload = json.loads(body.decode("utf-8", "replace"), strict=False)
        except ValueError, RecursionError:
            raise SolplanetProtocolError("Response is not valid JSON") from None
        if not isinstance(payload, dict):
            raise SolplanetProtocolError("Response is not a JSON object")
        return payload
