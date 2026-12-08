"""Tests for the HTTP client, the integration's protocol boundary."""

from __future__ import annotations

from typing import Any

import pytest
from aiohttp import ClientConnectionError
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.solplanet_inverter.client import (
    SolplanetClient,
    SolplanetConnectionError,
    SolplanetMultipleInvertersError,
    SolplanetNoInverterError,
    SolplanetProtocolError,
)

from .common import HOST, INVERTER, MODEL, PORT, FakeInverter, inverter_item


@pytest.fixture
def client(hass: HomeAssistant, inverter: FakeInverter) -> SolplanetClient:
    return SolplanetClient(async_get_clientsession(hass), HOST, PORT)


async def test_every_endpoint_is_requested_with_its_query(
    client: SolplanetClient, inverter: FakeInverter
) -> None:
    info = await client.get_inverter()
    assert (info.serial_number, info.model, info.software_version) == (INVERTER, MODEL, "V610")
    assert (await client.get_inverter_data(INVERTER)).ac_power == 2040

    base = f"http://{HOST}:8484"
    assert [str(url) for url in inverter.requests] == [
        f"{base}/getdev.cgi?device=2",
        f"{base}/getdevdata.cgi?device=2&sn={INVERTER}",
    ]


@pytest.mark.parametrize(
    ("host", "port", "expected"),
    [
        ("inverter.local", 8485, "http://inverter.local:8485/getdev.cgi?device=2"),
        ("2001:db8::1", 8484, "http://[2001:db8::1]:8484/getdev.cgi?device=2"),
        ("[2001:db8::1]", 8484, "http://[2001:db8::1]:8484/getdev.cgi?device=2"),
    ],
)
async def test_base_url(
    hass: HomeAssistant, inverter: FakeInverter, host: str, port: int, expected: str
) -> None:
    await SolplanetClient(async_get_clientsession(hass), host, port).get_inverter()
    assert str(inverter.requests[-1]) == expected


async def test_serial_numbers_are_escaped(client: SolplanetClient, inverter: FakeInverter) -> None:
    inverter.data["SN & 1"] = {"pac": 1}
    assert (await client.get_inverter_data("SN & 1")).ac_power == 1
    assert inverter.requests[-1].query["sn"] == "SN & 1"
    assert "SN+%26+1" in inverter.requests[-1].raw_query_string


async def test_items_without_serial_number_and_repeated_items_are_skipped(
    client: SolplanetClient, inverter: FakeInverter
) -> None:
    inverter.identity = {
        "inv": [None, "INV0", {"model": "no serial"}, inverter_item(), inverter_item()]
    }
    assert (await client.get_inverter()).serial_number == INVERTER


@pytest.mark.parametrize("items", [[], [None, {"model": "no serial"}]])
async def test_an_address_without_inverter_is_refused(
    client: SolplanetClient, inverter: FakeInverter, items: list[Any]
) -> None:
    inverter.identity = {"inv": items}
    with pytest.raises(SolplanetNoInverterError):
        await client.get_inverter()


async def test_an_address_with_several_inverters_is_refused(
    client: SolplanetClient, inverter: FakeInverter
) -> None:
    inverter.add_inverter("INV2")
    with pytest.raises(SolplanetMultipleInvertersError):
        await client.get_inverter()


@pytest.mark.parametrize("failure", [ClientConnectionError(), TimeoutError(), None])
async def test_failed_requests_raise_connection_error(
    client: SolplanetClient, inverter: FakeInverter, failure: Exception | None
) -> None:
    inverter.identity = failure
    with pytest.raises(SolplanetConnectionError):
        await client.get_inverter()


@pytest.mark.parametrize("payload", ["not json", "[]", {"inv": "not a list"}, {}])
async def test_unexpected_payloads_raise_protocol_error(
    client: SolplanetClient, inverter: FakeInverter, payload: Any
) -> None:
    inverter.identity = payload
    with pytest.raises(SolplanetProtocolError):
        await client.get_inverter()


async def test_invalid_host_raises_connection_error(hass: HomeAssistant) -> None:
    with pytest.raises(SolplanetConnectionError):
        SolplanetClient(async_get_clientsession(hass), "host:with:port%", PORT)
