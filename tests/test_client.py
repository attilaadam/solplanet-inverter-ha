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
    SolplanetProtocolError,
    SolplanetResponseError,
)

from .common import HOST, INVERTER, MODEL, ORIGIN, FakeLocalApi, inverter_item


@pytest.fixture
def client(hass: HomeAssistant, api: FakeLocalApi) -> SolplanetClient:
    """Return a client that talks to the fake api."""
    return SolplanetClient(async_get_clientsession(hass), HOST)


async def test_every_endpoint_is_requested_with_its_query(
    client: SolplanetClient, api: FakeLocalApi
) -> None:
    inverters = await client.get_inverters()
    assert (inverters[INVERTER].model, inverters[INVERTER].master_firmware) == (MODEL, "V610-M")
    assert (await client.get_inverter_data(INVERTER)).ac_power == 2040

    assert {str(url.origin()) for url in api.requests} == {ORIGIN}
    assert api.paths() == [
        "/getdev.cgi?device=2",
        f"/getdevdata.cgi?device=2&sn={INVERTER}",
    ]


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("api.local", "http://api.local:8484/getdev.cgi?device=2"),
        ("2001:db8::1", "http://[2001:db8::1]:8484/getdev.cgi?device=2"),
        ("[2001:db8::1]", "http://[2001:db8::1]:8484/getdev.cgi?device=2"),
    ],
)
async def test_the_inverter_is_reached_over_http_at_its_port(
    hass: HomeAssistant, api: FakeLocalApi, host: str, expected: str
) -> None:
    client = SolplanetClient(async_get_clientsession(hass), host)

    await client.get_inverters()

    assert str(api.requests[-1]) == expected


async def test_serial_numbers_are_escaped(client: SolplanetClient, api: FakeLocalApi) -> None:
    api.inverter_data["SN & 1"] = {"pac": 1}

    assert (await client.get_inverter_data("SN & 1")).ac_power == 1
    assert api.requests[-1].query["sn"] == "SN & 1"
    assert "SN+%26+1" in api.requests[-1].raw_query_string


async def test_items_without_serial_number_are_skipped_and_repeated_ones_count_once(
    client: SolplanetClient, api: FakeLocalApi
) -> None:
    api.inverters = {
        "inv": [
            None,
            "INV0",
            {"model": "no serial"},
            inverter_item(),
            inverter_item("INV2"),
            inverter_item(model="Repeated"),
        ]
    }

    inverters = await client.get_inverters()

    assert list(inverters) == [INVERTER, "INV2"]
    assert inverters[INVERTER].model == "Repeated"


async def test_an_address_may_report_no_inverter(
    client: SolplanetClient, api: FakeLocalApi
) -> None:
    api.inverters = {"inv": []}

    assert await client.get_inverters() == {}


async def test_bodies_are_decoded_leniently(client: SolplanetClient, api: FakeLocalApi) -> None:
    api.inverters = b'\n{"inv": [{"isn": "INV1", "model": "ASW\xff\ttab"}]}\r\n'

    inverters = await client.get_inverters()

    assert inverters[INVERTER].model == "ASW�\ttab"


@pytest.mark.parametrize("failure", [ClientConnectionError(), TimeoutError()])
async def test_unreachable_addresses_raise_connection_error(
    client: SolplanetClient, api: FakeLocalApi, failure: Exception
) -> None:
    api.inverters = failure

    with pytest.raises(SolplanetConnectionError):
        await client.get_inverters()


async def test_http_errors_raise_response_error(client: SolplanetClient, api: FakeLocalApi) -> None:
    api.inverter_data[INVERTER] = None

    with pytest.raises(SolplanetResponseError, match="HTTP 404"):
        await client.get_inverter_data(INVERTER)


@pytest.mark.parametrize("payload", ["not json", "[]", "[" * 100_000])
async def test_unexpected_payloads_raise_protocol_error(
    client: SolplanetClient, api: FakeLocalApi, payload: Any
) -> None:
    api.inverter_data[INVERTER] = payload

    with pytest.raises(SolplanetProtocolError):
        await client.get_inverter_data(INVERTER)


@pytest.mark.parametrize("payload", [{"inv": "not a list"}, {}])
async def test_an_inverter_list_is_required(
    client: SolplanetClient, api: FakeLocalApi, payload: Any
) -> None:
    api.inverters = payload

    with pytest.raises(SolplanetProtocolError):
        await client.get_inverters()


async def test_invalid_host_raises_connection_error(hass: HomeAssistant) -> None:
    with pytest.raises(SolplanetConnectionError):
        SolplanetClient(async_get_clientsession(hass), "host:with:port%")
