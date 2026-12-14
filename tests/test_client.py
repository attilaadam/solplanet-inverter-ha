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

from .common import DONGLE, HOST, INVERTER, MODEL, PORT, FakeDongle, inverter_item


@pytest.fixture
def client(hass: HomeAssistant, dongle: FakeDongle) -> SolplanetClient:
    """Return a client that talks to the fake stick."""
    return SolplanetClient(async_get_clientsession(hass), HOST, PORT)


async def test_every_endpoint_is_requested_with_its_query(
    client: SolplanetClient, dongle: FakeDongle
) -> None:
    dongle.add_battery()
    dongle.add_meter(submeter=True)

    assert (await client.get_dongle()).serial_number == DONGLE
    assert (await client.get_wlan()).signal_strength == -62
    inverters = await client.get_inverters()
    assert (inverters[INVERTER].model, inverters[INVERTER].master_firmware) == (MODEL, "V610-M")
    assert (await client.get_inverter_data(INVERTER)).ac_power == 2040
    assert (await client.get_battery_info(INVERTER)).serial_number == "BAT1"
    assert (await client.get_battery_data(INVERTER)).state_of_charge == 64
    assert (await client.get_meter_info()).submeter_enabled
    assert (await client.get_meter_data()).power == -128
    assert (await client.get_submeter_data()).power == 350
    assert (await client.get_meter_data(INVERTER)).power == -128
    assert (await client.get_submeter_data(INVERTER)).power == 350

    assert {str(url.origin()) for url in dongle.requests} == {f"http://{HOST}:8484"}
    assert dongle.paths() == [
        "/getdev.cgi",
        "/wlanget.cgi?info=2",
        "/getdev.cgi?device=2",
        f"/getdevdata.cgi?device=2&sn={INVERTER}",
        f"/getdev.cgi?device=4&sn={INVERTER}",
        f"/getdevdata.cgi?device=4&sn={INVERTER}",
        "/getdev.cgi?device=3",
        "/getdevdata.cgi?device=3",
        "/getdevdata.cgi?device=3&submeter=1",
        f"/getdevdata.cgi?device=3&sn={INVERTER}",
        f"/getdevdata.cgi?device=3&submeter=1&sn={INVERTER}",
    ]


@pytest.mark.parametrize(
    ("host", "port", "use_https", "expected"),
    [
        ("stick.local", 8485, False, "http://stick.local:8485/getdev.cgi"),
        ("stick.local", 443, True, "https://stick.local/getdev.cgi"),
        ("2001:db8::1", 8484, False, "http://[2001:db8::1]:8484/getdev.cgi"),
        ("[2001:db8::1]", 8443, True, "https://[2001:db8::1]:8443/getdev.cgi"),
    ],
)
async def test_base_url(
    hass: HomeAssistant, dongle: FakeDongle, host: str, port: int, use_https: bool, expected: str
) -> None:
    client = SolplanetClient(async_get_clientsession(hass), host, port, use_https=use_https)

    await client.get_dongle()

    assert str(dongle.requests[-1]) == expected


async def test_serial_numbers_are_escaped(client: SolplanetClient, dongle: FakeDongle) -> None:
    dongle.inverter_data["SN & 1"] = {"pac": 1}

    assert (await client.get_inverter_data("SN & 1")).ac_power == 1
    assert dongle.requests[-1].query["sn"] == "SN & 1"
    assert "SN+%26+1" in dongle.requests[-1].raw_query_string


async def test_items_without_serial_number_are_skipped_and_repeated_ones_count_once(
    client: SolplanetClient, dongle: FakeDongle
) -> None:
    dongle.inverters = {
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


async def test_a_stick_may_list_no_inverter(client: SolplanetClient, dongle: FakeDongle) -> None:
    dongle.inverters = {"inv": []}

    assert await client.get_inverters() == {}


async def test_bodies_are_decoded_leniently(client: SolplanetClient, dongle: FakeDongle) -> None:
    dongle.dongle = b'\n{"psn": "STICK1", "nam": "Stick\xff\ttab"}\r\n'

    info = await client.get_dongle()

    assert (info.serial_number, info.name) == ("STICK1", "Stick�\ttab")


@pytest.mark.parametrize("failure", [ClientConnectionError(), TimeoutError()])
async def test_unreachable_addresses_raise_connection_error(
    client: SolplanetClient, dongle: FakeDongle, failure: Exception
) -> None:
    dongle.dongle = failure

    with pytest.raises(SolplanetConnectionError):
        await client.get_dongle()


async def test_http_errors_raise_response_error(
    client: SolplanetClient, dongle: FakeDongle
) -> None:
    dongle.dongle = None

    with pytest.raises(SolplanetResponseError, match="HTTP 404"):
        await client.get_dongle()


@pytest.mark.parametrize("payload", ["not json", "[]", "[" * 100_000, {"nam": "no serial"}])
async def test_unexpected_payloads_raise_protocol_error(
    client: SolplanetClient, dongle: FakeDongle, payload: Any
) -> None:
    dongle.dongle = payload

    with pytest.raises(SolplanetProtocolError):
        await client.get_dongle()


@pytest.mark.parametrize("payload", [{"inv": "not a list"}, {}])
async def test_an_inverter_list_is_required(
    client: SolplanetClient, dongle: FakeDongle, payload: Any
) -> None:
    dongle.inverters = payload

    with pytest.raises(SolplanetProtocolError):
        await client.get_inverters()


async def test_invalid_host_raises_connection_error(hass: HomeAssistant) -> None:
    with pytest.raises(SolplanetConnectionError):
        SolplanetClient(async_get_clientsession(hass), "host:with:port%", PORT)
