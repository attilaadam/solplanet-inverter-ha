"""A fake Wi-Fi stick and sample payloads shared by the tests."""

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
ORIGIN = f"http://{HOST}:8484"

DONGLE = "STICK1"
DONGLE_NAME = "Wi-Fi Stick"
SECRETS = ("SECRET-KEY", "SECRET-PDK", "SECRET-SER")
SSID = "Test network"

INVERTER = "INV1"
MODEL = "ASW5000"
TITLE = MODEL

DONGLE_INFO = {
    "psn": DONGLE,
    "key": SECRETS[0],
    "typ": 5,
    "nam": DONGLE_NAME,
    "mod": "STICK-MODEL",
    "muf": "AISWEI",
    "brd": "AISWEI",
    "hw": "HW1",
    "sw": "SW1",
    "wsw": "MODULE",
    "tim": "2026-01-01 12:00:00",
    "pdk": SECRETS[1],
    "ser": SECRETS[2],
    "protocol": "V2.0",
    "host": "cloud.invalid",
    "port": 1883,
    "status": 0,
}

WLAN = {
    "mode": "STATION",
    "sid": SSID,
    "srh": -62,
    "ip": "192.0.2.10",
    "gtw": "192.0.2.1",
    "msk": "255.255.255.0",
}

INVERTER_DATA = {
    "flg": 1,
    "pac": 2040,
    "sac": 2050,
    "qac": 120,
    "eto": 12560,
    "etd": 243,
    "fac": 5001,
    "tmp": 315,
    "pf": 99,
    "hto": 1200,
    "wan": 0,
    "err": 0,
    "vac": [2301],
    "iac": [27],
    "pac1": 2040,
    "qac1": 120,
    "vpv": [3650, 3720],
    "ipv": [52, 48],
}

SLEEPING_INVERTER_DATA = {
    "flg": 255,
    "tmp": -32768,
    "fac": 65535,
    "pac": 4294967295,
    "sac": 4294967295,
    "qac": 2147483648,
    "eto": 4294967295,
    "etd": 4294967295,
    "hto": 4294967295,
    "vac": [],
    "iac": [],
    "vpv": [],
    "ipv": [],
}


def inverter_item(serial_number: str = INVERTER, model: str | None = MODEL) -> dict[str, Any]:
    """Return the identity of an inverter, optionally without a model."""
    item = {"isn": serial_number, "msw": "V610-M ", "ssw": "V610-S", "tsw": "V610-T"}
    if model:
        item["model"] = model
    return item


class FakeDongle:
    """Answer the integration's HTTP requests from in-memory payloads."""

    def __init__(self, aioclient_mock: AiohttpClientMocker) -> None:
        """Answer every HTTP request of the test."""
        self.dongle: Any = dict(DONGLE_INFO)
        self.wlan: Any = dict(WLAN)
        self.inverters: Any = {"inv": [inverter_item()]}
        self.inverter_data: dict[str, Any] = {INVERTER: dict(INVERTER_DATA)}
        self.requests: list[URL] = []
        aioclient_mock.get(re.compile(r"^https?://"), side_effect=self._respond)

    def add_inverter(self, serial_number: str, model: str | None = MODEL) -> None:
        """Serve one more inverter."""
        self.inverters["inv"].append(inverter_item(serial_number, model))
        self.inverter_data[serial_number] = dict(INVERTER_DATA)

    def remove_inverter(self, serial_number: str) -> None:
        """Stop serving an inverter."""
        self.inverters["inv"] = [
            item for item in self.inverters["inv"] if item["isn"] != serial_number
        ]
        del self.inverter_data[serial_number]

    def paths(self) -> list[str]:
        """Return the path and query of every request so far."""
        return [url.path_qs for url in self.requests]

    def _payload(self, url: URL) -> Any:
        """Return what the stick answers to a request: a payload, an exception or None."""
        device, serial_number = url.query.get("device"), url.query.get("sn", "")
        match url.path, device:
            case "/getdev.cgi", None:
                return self.dongle
            case "/getdev.cgi", "2":
                return self.inverters
            case "/getdevdata.cgi", "2":
                return self.inverter_data.get(serial_number)
            case "/wlanget.cgi", _ if url.query.get("info") == "2":
                return self.wlan
        return None

    async def _respond(self, method: str, url: URL, data: Any) -> AiohttpClientMockResponse:
        """Record a request and answer it as the stick would."""
        self.requests.append(url)
        payload = self._payload(url)
        if isinstance(payload, Exception):
            raise payload
        if payload is None:
            return AiohttpClientMockResponse(method, url, status=HTTPStatus.NOT_FOUND)
        if isinstance(payload, (str, bytes)):
            body = payload if isinstance(payload, bytes) else payload.encode()
            return AiohttpClientMockResponse(method, url, response=body)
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


def unique_ids(hass: HomeAssistant, entry_id: str) -> set[str]:
    """Return the unique ID of every entity of a config entry."""
    return {
        entity.unique_id
        for entity in er.async_entries_for_config_entry(er.async_get(hass), entry_id)
    }
