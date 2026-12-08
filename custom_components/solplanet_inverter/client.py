"""Read-only async client for the local JSON API of a Solplanet inverter.

This is the protocol boundary of the integration: all network I/O happens
here, responses leave as the typed models of ``models.py``, and every failure
is raised as a ``SolplanetError``. Response bodies are never logged.
"""

from __future__ import annotations

from typing import Any, Final

from aiohttp import ClientError, ClientSession, ClientTimeout
from yarl import URL

from .models import InverterData, InverterInfo

_TIMEOUT: Final = ClientTimeout(total=10)

_INFO_PATH: Final = "/getdev.cgi"
_DATA_PATH: Final = "/getdevdata.cgi"

_DEVICE_INVERTER: Final = 2


class SolplanetError(Exception):
    """Base class for all errors raised by the client."""


class SolplanetConnectionError(SolplanetError):
    """The address did not answer the request successfully."""


class SolplanetProtocolError(SolplanetError):
    """The address answered with a payload the client does not understand."""


class SolplanetNoInverterError(SolplanetError):
    """The address answered without reporting an inverter."""


class SolplanetMultipleInvertersError(SolplanetError):
    """The address reports more than one inverter, which is not supported."""


class SolplanetClient:
    """Typed access to the inverter served at one address."""

    def __init__(self, session: ClientSession, host: str, port: int) -> None:
        """Initialize the client without performing any I/O."""
        self._session = session
        try:
            self._base_url = URL.build(scheme="http", host=host.strip("[]"), port=port)
        except ValueError as err:
            raise SolplanetConnectionError("Invalid host or port") from err

    async def get_inverter(self) -> InverterInfo:
        """Return the identity of the one inverter served at the address.

        Items without a serial number are skipped. Anything but exactly one
        inverter is an error: the integration supports a single inverter.
        """
        payload = await self._get(_INFO_PATH, device=_DEVICE_INVERTER)
        items = payload.get("inv")
        if not isinstance(items, list):
            raise SolplanetProtocolError("Inverter identity has no inverter list")
        inverters = {
            inverter.serial_number: inverter
            for item in items
            if isinstance(item, dict) and (inverter := InverterInfo.from_payload(item))
        }
        if not inverters:
            raise SolplanetNoInverterError("No inverter is reported")
        if len(inverters) > 1:
            raise SolplanetMultipleInvertersError("More than one inverter is reported")
        return next(iter(inverters.values()))

    async def get_inverter_data(self, serial_number: str) -> InverterData:
        """Return live telemetry of the inverter."""
        return InverterData.from_payload(
            await self._get(_DATA_PATH, device=_DEVICE_INVERTER, sn=serial_number)
        )

    async def _get(self, path: str, **query: str | int) -> dict[str, Any]:
        """Fetch one endpoint and return its JSON object."""
        url = self._base_url.with_path(path).with_query(query)
        try:
            async with self._session.get(url, timeout=_TIMEOUT) as response:
                response.raise_for_status()
                payload = await response.json(content_type=None)
        except (ClientError, TimeoutError) as err:
            raise SolplanetConnectionError(f"Request failed: {type(err).__name__}") from err
        except ValueError as err:
            raise SolplanetProtocolError("Response is not valid JSON") from err
        if not isinstance(payload, dict):
            raise SolplanetProtocolError("Response is not a JSON object")
        return payload
