"""Tests for setting up a config entry and for the device it registers."""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import ClientConnectionError, ClientResponseError, RequestInfo
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_MODEL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from multidict import CIMultiDict, CIMultiDictProxy
from pytest_homeassistant.common import MockConfigEntry
from yarl import URL

from custom_components.solplanet_inverter.const import DOMAIN

from .common import HOST, INVERTER, MODEL, ORIGIN, FakeLocalApi, unique_ids
from .conftest import ENTRY_DATA

MANIFEST = Path(__file__).parents[1] / "custom_components" / DOMAIN / "manifest.json"

type Poll = Callable[[], Awaitable[None]]


def _devices(hass: HomeAssistant, entry: MockConfigEntry) -> dict[str, dr.DeviceEntry]:
    """Return every device of the entry by its identifier."""
    return {
        identifier: device
        for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
        for _, identifier in device.identifiers
    }


def test_the_integration_is_a_device() -> None:
    assert json.loads(MANIFEST.read_text(encoding="utf-8"))["integration_type"] == "device"


async def test_setup_registers_the_inverter_as_the_only_device(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    assert loaded_entry.state is ConfigEntryState.LOADED

    (inverter,) = _devices(hass, loaded_entry).values()
    assert inverter.identifiers == {(DOMAIN, INVERTER)}
    assert (inverter.name, inverter.manufacturer, inverter.model) == (
        f"Inverter {MODEL}",
        "Solplanet",
        MODEL,
    )
    assert inverter.serial_number == INVERTER
    assert inverter.via_device_id is None
    assert (inverter.hw_version, inverter.sw_version) == (None, None)


async def test_the_device_keeps_the_model_saved_at_setup(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, api: FakeLocalApi, poll: Poll
) -> None:
    api.inverters = {"inv": [{"isn": INVERTER, "model": "ASW6000"}]}

    await poll()

    assert _devices(hass, loaded_entry)[INVERTER].model == MODEL


async def test_setup_names_an_inverter_that_reported_no_model(
    hass: HomeAssistant, config_entry: MockConfigEntry, api: FakeLocalApi
) -> None:
    hass.config_entries.async_update_entry(config_entry, data={**ENTRY_DATA, CONF_MODEL: None})

    assert await hass.config_entries.async_setup(config_entry.entry_id)

    inverter = _devices(hass, config_entry)[INVERTER]
    assert (inverter.name, inverter.model) == ("Solplanet inverter", None)


async def test_setup_ignores_the_other_inverters_at_the_address(
    hass: HomeAssistant, config_entry: MockConfigEntry, api: FakeLocalApi
) -> None:
    api.add_inverter("INV2", "ASW8000")

    assert await hass.config_entries.async_setup(config_entry.entry_id)

    assert set(_devices(hass, config_entry)) == {INVERTER}
    assert not any(uid.startswith("INV2") for uid in unique_ids(hass, config_entry.entry_id))
    assert not any("INV2" in path for path in api.paths())


async def test_each_inverter_at_an_address_is_an_entry_of_its_own(
    hass: HomeAssistant, config_entry: MockConfigEntry, api: FakeLocalApi
) -> None:
    api.add_inverter("INV2", "ASW8000")
    other = MockConfigEntry(
        domain=DOMAIN, unique_id="INV2", data={**ENTRY_DATA, CONF_MODEL: "ASW8000"}
    )
    other.add_to_hass(hass)

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert other.state is ConfigEntryState.LOADED
    assert set(_devices(hass, config_entry)) == {INVERTER}
    assert set(_devices(hass, other)) == {"INV2"}
    assert _devices(hass, other)["INV2"].name == "Inverter ASW8000"


@pytest.mark.parametrize("telemetry", [ClientConnectionError(), None, "not json", ["no object"]])
async def test_setup_is_retried_while_the_telemetry_cannot_be_read(
    hass: HomeAssistant, config_entry: MockConfigEntry, api: FakeLocalApi, telemetry: Any
) -> None:
    api.inverter_data[INVERTER] = telemetry

    assert not await hass.config_entries.async_setup(config_entry.entry_id)

    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert config_entry.reason == "Failed to read the values of the Solplanet inverter"
    assert not _devices(hass, config_entry)


async def test_unload(hass: HomeAssistant, loaded_entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_unload(loaded_entry.entry_id)
    assert loaded_entry.state is ConfigEntryState.NOT_LOADED


async def test_setup_and_every_poll_only_ask_for_the_telemetry(
    hass: HomeAssistant, api: FakeLocalApi, loaded_entry: MockConfigEntry, poll: Poll
) -> None:
    polled = [f"/getdevdata.cgi?device=2&sn={INVERTER}"]
    assert api.paths() == polled
    assert {str(url.origin()) for url in api.requests} == {ORIGIN}
    api.requests.clear()

    await poll()

    assert api.paths() == polled


def _http_error(status: int) -> ClientResponseError:
    """Return the error aiohttp raises for a refused telemetry request, which names its URL."""
    url = URL(f"{ORIGIN}/getdevdata.cgi?device=2&sn={INVERTER}")
    request = RequestInfo(url, "GET", CIMultiDictProxy(CIMultiDict()), url)
    return ClientResponseError(request, (), status=status, message="Not Found")


@pytest.mark.parametrize(
    "failure",
    [
        _http_error(404),
        ClientConnectionError(f"Cannot connect to host {HOST}:8484"),
        None,
        "not json",
        {},
    ],
)
async def test_the_address_and_the_serial_number_stay_out_of_the_debug_log(
    hass: HomeAssistant,
    api: FakeLocalApi,
    loaded_entry: MockConfigEntry,
    poll: Poll,
    caplog: pytest.LogCaptureFixture,
    failure: Any,
) -> None:
    caplog.set_level(logging.DEBUG)
    caplog.clear()
    api.inverter_data[INVERTER] = failure

    await poll()

    assert not loaded_entry.runtime_data.last_update_success
    assert "Full error" in caplog.text
    assert HOST not in caplog.text
    assert INVERTER not in caplog.text


async def test_the_serial_number_stays_out_of_the_log_of_a_failed_setup(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    api: FakeLocalApi,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    api.remove_inverter(INVERTER)

    await hass.config_entries.async_setup(config_entry.entry_id)

    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert INVERTER not in caplog.text
    assert HOST not in caplog.text
