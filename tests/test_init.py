"""Tests for setting up and unloading a config entry."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from aiohttp import ClientConnectionError
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant.common import MockConfigEntry

from custom_components.solplanet_inverter.const import DOMAIN

from .common import HOST, INVERTER, MODEL, FakeInverter, inverter_item

MANIFEST = Path(__file__).parents[1] / "custom_components" / DOMAIN / "manifest.json"


def _devices(hass: HomeAssistant, entry: MockConfigEntry) -> list[dr.DeviceEntry]:
    return dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)


def test_the_integration_is_a_device_not_a_hub() -> None:
    assert json.loads(MANIFEST.read_text(encoding="utf-8"))["integration_type"] == "device"


async def test_setup_registers_the_inverter_as_the_only_device(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    assert loaded_entry.state is ConfigEntryState.LOADED

    (device,) = _devices(hass, loaded_entry)
    assert device.identifiers == {(DOMAIN, INVERTER)}
    assert (device.name, device.manufacturer, device.model) == (MODEL, "Solplanet", MODEL)
    assert (device.serial_number, device.sw_version) == (INVERTER, "V610")
    assert device.via_device_id is None


async def test_setup_names_an_inverter_without_model(
    hass: HomeAssistant, config_entry: MockConfigEntry, inverter: FakeInverter
) -> None:
    inverter.identity = {"inv": [inverter_item(model=None)]}

    assert await hass.config_entries.async_setup(config_entry.entry_id)

    (device,) = _devices(hass, config_entry)
    assert device.name == "Solplanet inverter"


@pytest.mark.parametrize(
    "identity", [ClientConnectionError(), None, {"unexpected": "payload"}, {"inv": []}]
)
async def test_setup_is_retried_while_the_inverter_cannot_be_identified(
    hass: HomeAssistant, config_entry: MockConfigEntry, inverter: FakeInverter, identity: Any
) -> None:
    inverter.identity = identity

    assert not await hass.config_entries.async_setup(config_entry.entry_id)

    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert not _devices(hass, config_entry)


async def test_setup_is_retried_while_the_inverter_reports_no_telemetry(
    hass: HomeAssistant, config_entry: MockConfigEntry, inverter: FakeInverter
) -> None:
    inverter.data[INVERTER] = ClientConnectionError()

    assert not await hass.config_entries.async_setup(config_entry.entry_id)

    assert config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_fails_for_an_address_with_several_inverters(
    hass: HomeAssistant, config_entry: MockConfigEntry, inverter: FakeInverter
) -> None:
    inverter.add_inverter("INV2")

    assert not await hass.config_entries.async_setup(config_entry.entry_id)

    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    assert not _devices(hass, config_entry)
    assert not hass.states.async_all("sensor")


async def test_setup_fails_for_another_inverter_than_the_configured_one(
    hass: HomeAssistant, config_entry: MockConfigEntry, inverter: FakeInverter
) -> None:
    inverter.identity = {"inv": [inverter_item("INV2")]}

    assert not await hass.config_entries.async_setup(config_entry.entry_id)

    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    assert not _devices(hass, config_entry)


async def test_unload(hass: HomeAssistant, loaded_entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_unload(loaded_entry.entry_id)
    assert loaded_entry.state is ConfigEntryState.NOT_LOADED


async def test_the_inverter_is_identified_once_and_then_only_polled(
    hass: HomeAssistant, inverter: FakeInverter, loaded_entry: MockConfigEntry
) -> None:
    await loaded_entry.runtime_data.async_refresh()

    assert [url.path for url in inverter.requests] == [
        "/getdev.cgi",
        "/getdevdata.cgi",
        "/getdevdata.cgi",
    ]


async def test_the_address_stays_out_of_the_log(
    hass: HomeAssistant,
    inverter: FakeInverter,
    loaded_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    inverter.data[INVERTER] = ClientConnectionError()

    await loaded_entry.runtime_data.async_refresh()

    assert not loaded_entry.runtime_data.last_update_success
    assert HOST not in caplog.text
