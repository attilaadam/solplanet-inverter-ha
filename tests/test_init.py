"""Tests for setting up a config entry and for the device it registers."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import ClientConnectionError
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant.common import MockConfigEntry

from custom_components.solplanet_inverter.const import DOMAIN

from .common import HOST, INVERTER, MODEL, ORIGIN, FakeLocalApi, inverter_item, unique_ids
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
    assert inverter.hw_version is None


async def test_the_device_names_the_role_of_each_firmware(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, api: FakeLocalApi, poll: Poll
) -> None:
    assert _devices(hass, loaded_entry)[INVERTER].sw_version == (
        "Master: V610-M / Slave: V610-S / Security: V610-T"
    )

    api.inverters = {"inv": [{"isn": INVERTER, "model": "ASW6000", "tsw": "V611-T"}]}
    await poll()

    inverter = _devices(hass, loaded_entry)[INVERTER]
    assert (inverter.model, inverter.sw_version) == ("ASW6000", "Security: V611-T")


async def test_setup_names_an_inverter_that_reports_no_model(
    hass: HomeAssistant, config_entry: MockConfigEntry, api: FakeLocalApi
) -> None:
    api.inverters = {"inv": [{"isn": INVERTER}]}

    assert await hass.config_entries.async_setup(config_entry.entry_id)

    inverter = _devices(hass, config_entry)[INVERTER]
    assert (inverter.name, inverter.model, inverter.sw_version) == (
        "Solplanet inverter",
        None,
        None,
    )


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
    other = MockConfigEntry(domain=DOMAIN, unique_id="INV2", data=dict(ENTRY_DATA))
    other.add_to_hass(hass)

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert other.state is ConfigEntryState.LOADED
    assert set(_devices(hass, config_entry)) == {INVERTER}
    assert set(_devices(hass, other)) == {"INV2"}
    assert _devices(hass, other)["INV2"].name == "Inverter ASW8000"


@pytest.mark.parametrize(
    "inverters",
    [
        ClientConnectionError(),
        None,
        {"no": "list"},
        {"inv": []},
        {"inv": [inverter_item("INV2")]},
    ],
)
async def test_setup_is_retried_while_the_inverter_is_not_reported(
    hass: HomeAssistant, config_entry: MockConfigEntry, api: FakeLocalApi, inverters: Any
) -> None:
    api.inverters = inverters

    assert not await hass.config_entries.async_setup(config_entry.entry_id)

    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert not _devices(hass, config_entry)


@pytest.mark.parametrize(
    ("inverters", "reason"),
    [
        ({"inv": []}, "No inverter is reported at the configured address"),
        (
            {"inv": [inverter_item("INV2")]},
            "The configured inverter is not reported at its address",
        ),
        (None, "Failed to read the values of the Solplanet inverter"),
    ],
)
async def test_a_failed_setup_says_whether_the_inverter_or_every_inverter_is_missing(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    api: FakeLocalApi,
    inverters: Any,
    reason: str,
) -> None:
    api.inverters = inverters

    await hass.config_entries.async_setup(config_entry.entry_id)

    assert config_entry.reason == reason


async def test_unload(hass: HomeAssistant, loaded_entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_unload(loaded_entry.entry_id)
    assert loaded_entry.state is ConfigEntryState.NOT_LOADED


async def test_a_poll_only_asks_for_the_inverter_list_and_the_telemetry(
    hass: HomeAssistant, api: FakeLocalApi, loaded_entry: MockConfigEntry, poll: Poll
) -> None:
    polled = ["/getdev.cgi?device=2", f"/getdevdata.cgi?device=2&sn={INVERTER}"]
    assert api.paths() == polled
    assert {str(url.origin()) for url in api.requests} == {ORIGIN}
    api.requests.clear()

    await poll()

    assert api.paths() == polled


async def test_a_poll_stops_at_the_first_request_that_cannot_reach_the_inverter(
    hass: HomeAssistant, api: FakeLocalApi, loaded_entry: MockConfigEntry, poll: Poll
) -> None:
    api.inverter_data[INVERTER] = ClientConnectionError()
    api.requests.clear()

    await poll()

    assert not loaded_entry.runtime_data.last_update_success
    assert api.paths()[-1] == f"/getdevdata.cgi?device=2&sn={INVERTER}"


async def test_the_serial_numbers_stay_out_of_the_log(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    api: FakeLocalApi,
    caplog: pytest.LogCaptureFixture,
) -> None:
    api.inverters = {"inv": [inverter_item("INV2")]}

    await hass.config_entries.async_setup(config_entry.entry_id)

    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert INVERTER not in caplog.text


async def test_the_address_stays_out_of_the_log(
    hass: HomeAssistant,
    api: FakeLocalApi,
    loaded_entry: MockConfigEntry,
    poll: Poll,
    caplog: pytest.LogCaptureFixture,
) -> None:
    api.inverters = ClientConnectionError()

    await poll()

    assert not loaded_entry.runtime_data.last_update_success
    assert HOST not in caplog.text
