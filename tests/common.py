"""A fake Wi-Fi stick and sample payloads shared by the tests."""

from __future__ import annotations

import json
import re
from http import HTTPStatus
from typing import Any

from aiohttp import ClientConnectionError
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

DONGLE = "STICK1"
DONGLE_NAME = "Wi-Fi Stick"
TITLE = DONGLE_NAME
SECRETS = ("SECRET-KEY", "SECRET-PDK", "SECRET-SER")
SSID = "Test network"

INVERTER = "INV1"
MODEL = "ASW5000"
BATTERY = f"{INVERTER}_battery"
METER = f"{DONGLE}_meter"
SUBMETER = f"{DONGLE}_submeter"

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

BATTERY_INFO = {
    "type": 1,
    "mod_r": 2,
    "isn": "BAT1",
    "charge_max": 100,
    "discharge_max": 10,
    "battery": {
        "manufactoty": "Battery maker",
        "partno": "BATTERY-MODEL",
        "softwarever": "BMS1",
        "hardwarever": "BMSHW1",
    },
}

BATTERY_DATA = {
    "flg": 1,
    "ppv": 2400,
    "etdpv": 51,
    "etopv": 8400,
    "cst": 10,
    "bst": 2,
    "vb": 5120,
    "cb": 48,
    "pb": 246,
    "tb": 221,
    "soc": 64,
    "soh": 98,
    "cli": 500,
    "clo": 500,
    "ebi": 3200,
    "ebo": 2900,
    "eaci": 120,
    "eaco": 3100,
    "vesp": 2300,
    "cesp": 12,
    "fesp": 5000,
    "pesp": 276,
    "rpesp": 10,
    "etdesp": 4,
    "etoesp": 96,
    "charge_ac_td": 0,
    "charge_ac_to": 120,
    "vl1esp": 2300,
    "il1esp": 12,
    "pac1esp": 276,
    "qac1esp": 10,
}

NO_BATTERY_DATA = {"flg": 0, "cst": 0, "bst": 0, "vb": 0, "cb": 0, "pb": 0, "tb": 0, "soc": 0}
NO_METER_DATA = {"flg": 0, "pac": 0, "itd": 0, "otd": 0, "iet": 0, "oet": 0}

METER_INFO = {
    "mod": 1,
    "enb": 1,
    "sn": "METER1",
    "manufactory": "Meter maker",
    "name": "METER-MODEL",
    "sec_enb": 0,
}
SUBMETER_INFO = METER_INFO | {
    "sec_enb": 1,
    "sec_sn": "METER2",
    "sec_manufactory": "Submeter maker",
    "sec_name": "SUBMETER-MODEL",
}
METER_DATA = {"flg": 1, "pac": -128, "itd": 284, "otd": 512, "iet": 4520, "oet": 6000}
SUBMETER_DATA = {"flg": 1, "pac": 350, "itd": 120, "otd": 0, "iet": 2310, "oet": 0}


def inverter_item(serial_number: str = INVERTER, model: str | None = MODEL) -> dict[str, Any]:
    """Return the identity of an inverter, optionally without a model."""
    item = {"isn": serial_number, "msw": "V610-M ", "ssw": "V610-S", "tsw": "V610-T"}
    if model:
        item["model"] = model
    return item


class FakeDongle:
    """Answer the integration's HTTP requests from in-memory payloads."""

    def __init__(self, aioclient_mock: AiohttpClientMocker) -> None:
        """Answer every HTTP and HTTPS request of the test."""
        self.dongle: Any = dict(DONGLE_INFO)
        self.wlan: Any = dict(WLAN)
        self.inverters: Any = {"inv": [inverter_item()]}
        self.inverter_data: dict[str, Any] = {INVERTER: dict(INVERTER_DATA)}
        self.battery_info: dict[str, Any] = {INVERTER: {"type": 0, "mod_r": 0}}
        self.battery_data: dict[str, Any] = {INVERTER: dict(NO_BATTERY_DATA)}
        self.meter_info: Any = {"mod": 0, "enb": 0, "sec_enb": 0}
        self.meter_data: Any = dict(NO_METER_DATA)
        self.submeter_data: Any = dict(NO_METER_DATA)
        self.schemes = {"http", "https"}
        self.meter_needs_serial = False
        self.requests: list[URL] = []
        aioclient_mock.get(re.compile(r"^https?://"), side_effect=self._respond)

    def add_inverter(self, serial_number: str, model: str | None = MODEL) -> None:
        """Serve one more inverter, without a battery."""
        self.inverters["inv"].append(inverter_item(serial_number, model))
        self.inverter_data[serial_number] = dict(INVERTER_DATA)
        self.battery_info[serial_number] = {"type": 0, "mod_r": 0}
        self.battery_data[serial_number] = dict(NO_BATTERY_DATA)

    def remove_inverter(self, serial_number: str) -> None:
        """Stop serving an inverter."""
        self.inverters["inv"] = [
            item for item in self.inverters["inv"] if item["isn"] != serial_number
        ]
        for payloads in (self.inverter_data, self.battery_info, self.battery_data):
            del payloads[serial_number]

    def add_battery(self, serial_number: str = INVERTER) -> None:
        """Give an inverter a battery."""
        self.battery_info[serial_number] = json.loads(json.dumps(BATTERY_INFO))
        self.battery_data[serial_number] = dict(BATTERY_DATA)

    def add_meter(self, *, submeter: bool = False) -> None:
        """Give the stick an energy meter, and optionally a submeter."""
        self.meter_info = dict(SUBMETER_INFO if submeter else METER_INFO)
        self.meter_data = dict(METER_DATA)
        if submeter:
            self.submeter_data = dict(SUBMETER_DATA)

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
            case "/getdev.cgi", "3":
                return self.meter_info
            case "/getdev.cgi", "4":
                return self.battery_info.get(serial_number)
            case "/getdevdata.cgi", "2":
                return self.inverter_data.get(serial_number)
            case "/getdevdata.cgi", "3" if self.meter_needs_serial and not serial_number:
                return None
            case "/getdevdata.cgi", "3":
                return self.submeter_data if "submeter" in url.query else self.meter_data
            case "/getdevdata.cgi", "4":
                return self.battery_data.get(serial_number)
            case "/wlanget.cgi", _ if url.query.get("info") == "2":
                return self.wlan
        return None

    async def _respond(self, method: str, url: URL, data: Any) -> AiohttpClientMockResponse:
        """Record a request and answer it as the stick would."""
        self.requests.append(url)
        if url.scheme not in self.schemes:
            raise ClientConnectionError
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
