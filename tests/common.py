"""A fake inverter and sample payloads shared by the tests.

The payloads are synthetic: they exercise the integration's code paths and do
not document what any real firmware returns.
"""

from __future__ import annotations

import re
from http import HTTPStatus
from typing import Any

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)
from yarl import URL

from custom_components.solplanet_inverter.const import DOMAIN

HOST = "192.0.2.10"
PORT = 8484

INVERTER = "INV1"
MODEL = "ASW5000"
TITLE = f"{MODEL} ({INVERTER})"

INVERTER_DATA = {
    "flg": 1,
    "pac": 2040,
    "eto": 12560,
    "etd": 243,
    "fac": 5001,
    "tmp": 315,
    "pf": 99,
    "hto": 1200,
    "vpv": [3650, 3720],
    "ipv": [52, 48],
}


def inverter_item(serial_number: str = INVERTER, model: str | None = MODEL) -> dict[str, Any]:
    """Return the identity of an inverter, optionally without a model."""
    item = {"isn": serial_number, "msw": "V610"}
    if model:
        item["model"] = model
    return item


class FakeInverter:
    """Answer the integration's HTTP requests from in-memory payloads.

    ``identity`` and each value of ``data`` hold what an endpoint returns: a
    JSON payload, an exception to raise instead, or None to answer HTTP 404.
    """

    def __init__(self, aioclient_mock: AiohttpClientMocker) -> None:
        """Start as an address that serves one inverter."""
        self.identity: Any = {"inv": [inverter_item()]}
        self.data: dict[str, Any] = {INVERTER: dict(INVERTER_DATA)}
        self.requests: list[URL] = []
        aioclient_mock.get(re.compile(r"^http://"), side_effect=self._respond)

    def add_inverter(self, serial_number: str) -> None:
        """Serve one more inverter at the same address."""
        self.identity["inv"].append(inverter_item(serial_number))
        self.data[serial_number] = dict(INVERTER_DATA)

    def _payload(self, url: URL) -> Any:
        if url.query.get("device") != "2":
            return None
        if url.path == "/getdevdata.cgi":
            return self.data.get(url.query.get("sn", ""))
        return self.identity

    async def _respond(self, method: str, url: URL, data: Any) -> AiohttpClientMockResponse:
        self.requests.append(url)
        payload = self._payload(url)
        if isinstance(payload, Exception):
            raise payload
        if payload is None:
            return AiohttpClientMockResponse(method, url, status=HTTPStatus.NOT_FOUND)
        if isinstance(payload, str):
            return AiohttpClientMockResponse(method, url, text=payload)
        return AiohttpClientMockResponse(method, url, json=payload)


def entity_id(hass: HomeAssistant, unique_id: str) -> str | None:
    """Return the entity ID of the sensor registered under a unique ID."""
    return er.async_get(hass).async_get_entity_id("sensor", DOMAIN, unique_id)


def sensor_state(hass: HomeAssistant, unique_id: str) -> State | None:
    """Return the state object of the sensor registered under a unique ID."""
    if (sensor_id := entity_id(hass, unique_id)) is None:
        return None
    return hass.states.get(sensor_id)


def sensor_value(hass: HomeAssistant, unique_id: str) -> str | None:
    """Return the state of the sensor registered under a unique ID."""
    state = sensor_state(hass, unique_id)
    return state.state if state else None
