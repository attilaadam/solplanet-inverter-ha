"""Tests for setting up a config entry and for the devices it registers."""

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
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.solplanet_inverter.const import DOMAIN

from .common import (
    BATTERY,
    DONGLE,
    DONGLE_INFO,
    HOST,
    INVERTER,
    METER,
    MODEL,
    NO_BATTERY_DATA,
    NO_METER_DATA,
    SUBMETER,
    FakeDongle,
    unique_ids,
)

MANIFEST = Path(__file__).parents[1] / "custom_components" / DOMAIN / "manifest.json"

type Poll = Callable[[], Awaitable[None]]


def _devices(hass: HomeAssistant, entry: MockConfigEntry) -> dict[str, dr.DeviceEntry]:
    """Return every device of the entry by its identifier."""
    return {
        identifier: device
        for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
        for _, identifier in device.identifiers
    }


def test_the_integration_is_a_hub() -> None:
    assert json.loads(MANIFEST.read_text(encoding="utf-8"))["integration_type"] == "hub"


async def test_setup_registers_the_stick_and_its_inverter(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    assert loaded_entry.state is ConfigEntryState.LOADED

    devices = _devices(hass, loaded_entry)
    assert set(devices) == {DONGLE, INVERTER}
    stick, inverter = devices[DONGLE], devices[INVERTER]
    assert (stick.name, stick.manufacturer, stick.model) == (
        "Solplanet Wi-Fi stick",
        "AISWEI",
        "STICK-MODEL",
    )
    assert (stick.serial_number, stick.sw_version, stick.hw_version) == (DONGLE, "SW1", "HW1")
    assert stick.via_device_id is None
    assert (inverter.name, inverter.manufacturer, inverter.model) == (
        f"Inverter {MODEL}",
        "Solplanet",
        MODEL,
    )
    assert inverter.serial_number == INVERTER
    assert inverter.sw_version == "V610-M / V610-S / V610-T"
    assert inverter.via_device_id == stick.id


async def test_setup_names_devices_that_do_not_name_themselves(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle
) -> None:
    dongle.dongle = {"psn": DONGLE}
    dongle.inverters = {"inv": [{"isn": INVERTER}]}

    assert await hass.config_entries.async_setup(config_entry.entry_id)

    devices = _devices(hass, config_entry)
    assert (devices[DONGLE].name, devices[DONGLE].manufacturer) == (
        "Solplanet Wi-Fi stick",
        "Solplanet",
    )
    assert (devices[INVERTER].name, devices[INVERTER].sw_version) == ("Solplanet inverter", None)


async def test_setup_registers_every_inverter_battery_and_meter(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle
) -> None:
    dongle.add_inverter("INV2", "ASW8000")
    dongle.add_battery("INV2")
    dongle.add_meter(submeter=True)

    assert await hass.config_entries.async_setup(config_entry.entry_id)

    devices = _devices(hass, config_entry)
    assert set(devices) == {DONGLE, INVERTER, "INV2", "INV2_battery", METER, SUBMETER}
    battery, meter, submeter = devices["INV2_battery"], devices[METER], devices[SUBMETER]
    assert (battery.name, battery.manufacturer, battery.model) == (
        "Battery",
        "Battery maker",
        "BATTERY-MODEL",
    )
    assert (battery.serial_number, battery.sw_version, battery.hw_version) == (
        "BAT1",
        "BMS1",
        "BMSHW1",
    )
    assert battery.via_device_id == devices["INV2"].id
    assert (meter.name, meter.manufacturer, meter.model, meter.serial_number) == (
        "Energy meter",
        "Meter maker",
        "METER-MODEL",
        "METER1",
    )
    assert (submeter.name, submeter.manufacturer, submeter.model, submeter.serial_number) == (
        "Energy submeter",
        "Submeter maker",
        "SUBMETER-MODEL",
        "METER2",
    )
    assert meter.via_device_id == submeter.via_device_id == devices[DONGLE].id


async def test_devices_that_report_nothing_are_not_registered(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle
) -> None:
    dongle.meter_info = {"sec_enb": 1}

    assert await hass.config_entries.async_setup(config_entry.entry_id)

    assert set(_devices(hass, config_entry)) == {DONGLE, INVERTER}
    assert not any(
        "battery" in uid or "meter" in uid for uid in unique_ids(hass, config_entry.entry_id)
    )


async def test_a_submeter_needs_to_be_enabled(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle
) -> None:
    dongle.add_meter(submeter=True)
    dongle.meter_info["sec_enb"] = 0

    assert await hass.config_entries.async_setup(config_entry.entry_id)

    assert set(_devices(hass, config_entry)) == {DONGLE, INVERTER, METER}
    assert not any("submeter=1" in path for path in dongle.paths())


async def test_setup_survives_endpoints_the_stick_does_not_have(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle
) -> None:
    dongle.wlan = dongle.meter_info = dongle.meter_data = None
    dongle.battery_data[INVERTER] = "not json"

    assert await hass.config_entries.async_setup(config_entry.entry_id)

    assert set(_devices(hass, config_entry)) == {DONGLE, INVERTER}


async def test_setup_loads_a_stick_that_lists_no_inverter_yet(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle
) -> None:
    dongle.inverters = {"inv": []}

    assert await hass.config_entries.async_setup(config_entry.entry_id)

    assert set(_devices(hass, config_entry)) == {DONGLE}


@pytest.mark.parametrize(
    "identity", [ClientConnectionError(), None, {"unexpected": "payload"}, "not json"]
)
async def test_setup_is_retried_while_the_stick_cannot_be_identified(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle, identity: Any
) -> None:
    dongle.dongle = identity

    assert not await hass.config_entries.async_setup(config_entry.entry_id)

    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert not _devices(hass, config_entry)


@pytest.mark.parametrize("inverters", [ClientConnectionError(), None, {"no": "list"}])
async def test_setup_is_retried_while_the_stick_does_not_list_its_inverters(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle, inverters: Any
) -> None:
    dongle.inverters = inverters

    assert not await hass.config_entries.async_setup(config_entry.entry_id)

    assert config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_fails_for_another_stick_than_the_configured_one(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle
) -> None:
    dongle.dongle = DONGLE_INFO | {"psn": "STICK2"}

    assert not await hass.config_entries.async_setup(config_entry.entry_id)

    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    assert not _devices(hass, config_entry)


async def test_unload(hass: HomeAssistant, loaded_entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_unload(loaded_entry.entry_id)
    assert loaded_entry.state is ConfigEntryState.NOT_LOADED


async def test_the_stick_is_identified_once_and_then_only_polled(
    hass: HomeAssistant, dongle: FakeDongle, loaded_entry: MockConfigEntry, poll: Poll
) -> None:
    setup = [
        "/getdev.cgi",
        "/wlanget.cgi?info=2",
        "/getdev.cgi?device=2",
        f"/getdevdata.cgi?device=2&sn={INVERTER}",
        f"/getdevdata.cgi?device=4&sn={INVERTER}",
        "/getdev.cgi?device=3",
        "/getdevdata.cgi?device=3",
        f"/getdevdata.cgi?device=3&sn={INVERTER}",
    ]
    assert dongle.paths() == setup

    await poll()

    assert dongle.paths()[len(setup) :] == [
        "/wlanget.cgi?info=2",
        "/getdev.cgi?device=2",
        f"/getdevdata.cgi?device=2&sn={INVERTER}",
    ]


async def test_known_batteries_and_meters_are_polled_every_time(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle, poll: Poll
) -> None:
    dongle.add_battery()
    dongle.add_meter(submeter=True)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    dongle.requests.clear()

    await poll()

    assert dongle.paths() == [
        "/wlanget.cgi?info=2",
        "/getdev.cgi?device=2",
        f"/getdevdata.cgi?device=2&sn={INVERTER}",
        f"/getdevdata.cgi?device=4&sn={INVERTER}",
        f"/getdev.cgi?device=4&sn={INVERTER}",
        "/getdevdata.cgi?device=3",
        "/getdevdata.cgi?device=3&submeter=1",
    ]


async def test_meters_that_only_answer_for_an_inverter_are_found_and_polled_that_way(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle, poll: Poll
) -> None:
    dongle.add_meter(submeter=True)
    dongle.meter_needs_serial = True
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    assert {METER, SUBMETER} <= set(_devices(hass, config_entry))
    dongle.requests.clear()
    await poll()

    assert dongle.paths()[-2:] == [
        f"/getdevdata.cgi?device=3&sn={INVERTER}",
        f"/getdevdata.cgi?device=3&submeter=1&sn={INVERTER}",
    ]
    assert config_entry.runtime_data.data.meter.data.power == -128


async def test_a_poll_stops_at_the_first_request_that_cannot_reach_the_stick(
    hass: HomeAssistant, dongle: FakeDongle, loaded_entry: MockConfigEntry, poll: Poll
) -> None:
    dongle.add_inverter("INV2")
    dongle.inverter_data[INVERTER] = ClientConnectionError()
    dongle.requests.clear()

    await poll()

    assert not loaded_entry.runtime_data.last_update_success
    assert dongle.paths()[-1] == f"/getdevdata.cgi?device=2&sn={INVERTER}"


@pytest.mark.usefixtures("discover_always")
async def test_devices_that_appear_later_are_registered(
    hass: HomeAssistant, dongle: FakeDongle, loaded_entry: MockConfigEntry, poll: Poll
) -> None:
    dongle.add_inverter("INV2", "ASW8000")
    dongle.add_battery()
    dongle.add_meter(submeter=True)

    await poll()

    assert set(_devices(hass, loaded_entry)) == {
        DONGLE,
        INVERTER,
        "INV2",
        BATTERY,
        METER,
        SUBMETER,
    }
    assert {"INV2_ac_power", f"{BATTERY}_state_of_charge", f"{METER}_power"} <= unique_ids(
        hass, loaded_entry.entry_id
    )


async def test_a_new_inverter_is_looked_at_for_a_battery_right_away(
    hass: HomeAssistant, dongle: FakeDongle, loaded_entry: MockConfigEntry, poll: Poll
) -> None:
    dongle.add_inverter("INV2")
    dongle.add_battery("INV2")
    dongle.add_battery()

    await poll()
    assert set(_devices(hass, loaded_entry)) == {DONGLE, INVERTER, "INV2", "INV2_battery", BATTERY}

    dongle.add_meter()
    await poll()
    assert METER not in _devices(hass, loaded_entry)


async def test_known_devices_are_set_up_again_while_they_report_nothing(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle
) -> None:
    dongle.add_battery()
    dongle.add_meter(submeter=True)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    entities = unique_ids(hass, config_entry.entry_id)

    dongle.battery_data[INVERTER] = dict(NO_BATTERY_DATA)
    dongle.meter_data = dict(NO_METER_DATA)
    dongle.submeter_data = None
    assert await hass.config_entries.async_reload(config_entry.entry_id)

    assert set(_devices(hass, config_entry)) == {DONGLE, INVERTER, BATTERY, METER, SUBMETER}
    assert unique_ids(hass, config_entry.entry_id) == entities
    assert len(hass.states.async_all("sensor")) == len(entities)


async def _remove_device(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    entry: MockConfigEntry,
    identifier: str,
) -> bool:
    """Ask Home Assistant to delete a device, and tell whether it allowed it."""
    assert await async_setup_component(hass, "config", {})
    client = await hass_ws_client(hass)
    response = await client.remove_device(_devices(hass, entry)[identifier].id)
    await hass.async_block_till_done()
    return bool(response["success"])


@pytest.mark.parametrize("identifier", [DONGLE, INVERTER, BATTERY, METER, SUBMETER])
async def test_devices_that_are_reported_cannot_be_deleted(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    config_entry: MockConfigEntry,
    dongle: FakeDongle,
    identifier: str,
) -> None:
    dongle.add_battery()
    dongle.add_meter(submeter=True)
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    assert not await _remove_device(hass, hass_ws_client, config_entry, identifier)

    assert identifier in _devices(hass, config_entry)


async def test_devices_that_are_gone_can_be_deleted_and_come_back_when_reported_again(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    config_entry: MockConfigEntry,
    dongle: FakeDongle,
    poll: Poll,
) -> None:
    dongle.add_inverter("INV2")
    dongle.add_battery()
    dongle.add_meter(submeter=True)
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    dongle.remove_inverter("INV2")
    dongle.battery_data[INVERTER] = dict(NO_BATTERY_DATA)
    dongle.meter_data = dict(NO_METER_DATA)
    dongle.submeter_data = None
    await poll()
    assert "INV2" in _devices(hass, config_entry)

    for identifier in ("INV2", BATTERY, METER, SUBMETER):
        assert await _remove_device(hass, hass_ws_client, config_entry, identifier)

    assert config_entry.state is ConfigEntryState.LOADED
    assert set(_devices(hass, config_entry)) == {DONGLE, INVERTER}
    assert not any(
        uid.startswith(("INV2", BATTERY, METER, SUBMETER))
        for uid in unique_ids(hass, config_entry.entry_id)
    )

    dongle.add_inverter("INV2")
    await poll()
    assert "INV2" in _devices(hass, config_entry)
    assert "INV2_ac_power" in unique_ids(hass, config_entry.entry_id)


async def test_any_device_can_be_deleted_while_the_entry_is_not_loaded(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    loaded_entry: MockConfigEntry,
    dongle: FakeDongle,
) -> None:
    dongle.dongle = ClientConnectionError()
    await hass.config_entries.async_reload(loaded_entry.entry_id)
    assert loaded_entry.state is ConfigEntryState.SETUP_RETRY

    assert await _remove_device(hass, hass_ws_client, loaded_entry, INVERTER)

    assert set(_devices(hass, loaded_entry)) == {DONGLE}
    assert loaded_entry.state is ConfigEntryState.SETUP_RETRY


async def test_no_device_can_be_deleted_while_the_entry_is_being_set_up(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    loaded_entry: MockConfigEntry,
    dongle: FakeDongle,
    poll: Poll,
) -> None:
    dongle.add_inverter("INV2")
    await poll()
    dongle.remove_inverter("INV2")
    await poll()
    loaded_entry.mock_state(hass, ConfigEntryState.SETUP_IN_PROGRESS)

    assert not await _remove_device(hass, hass_ws_client, loaded_entry, "INV2")

    assert "INV2" in _devices(hass, loaded_entry)


async def test_a_deleted_device_is_not_registered_again_by_a_poll_before_the_reload(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    config_entry: MockConfigEntry,
    dongle: FakeDongle,
    poll: Poll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dongle.add_battery()
    dongle.add_meter(submeter=True)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    dongle.battery_data[INVERTER] = dict(NO_BATTERY_DATA)
    dongle.meter_data = dict(NO_METER_DATA)
    dongle.submeter_data = dict(NO_METER_DATA)
    await poll()
    monkeypatch.setattr(hass.config_entries, "async_schedule_reload", lambda entry_id: None)

    for identifier in (BATTERY, METER, SUBMETER):
        assert await _remove_device(hass, hass_ws_client, config_entry, identifier)
    await poll()

    assert set(_devices(hass, config_entry)) == {DONGLE, INVERTER}


async def test_a_battery_keeps_its_identity_while_the_stick_does_not_answer_for_it(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle, poll: Poll
) -> None:
    dongle.add_battery()
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    identity = _devices(hass, config_entry)[BATTERY]

    dongle.battery_info[INVERTER] = None
    await poll()

    battery = _devices(hass, config_entry)[BATTERY]
    assert battery.model is not None
    assert (battery.model, battery.serial_number, battery.manufacturer, battery.sw_version) == (
        identity.model,
        identity.serial_number,
        identity.manufacturer,
        identity.sw_version,
    )


async def test_meters_are_asked_for_another_inverter_when_theirs_is_gone(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle, poll: Poll
) -> None:
    dongle.add_inverter("INV2")
    dongle.add_meter()
    dongle.meter_needs_serial = True
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    dongle.remove_inverter(INVERTER)
    dongle.requests.clear()
    await poll()

    assert "/getdevdata.cgi?device=3&sn=INV2" in dongle.paths()
    assert config_entry.runtime_data.data.meter.data.power == -128


async def test_the_serial_number_of_the_stick_stays_out_of_the_log(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    dongle: FakeDongle,
    caplog: pytest.LogCaptureFixture,
) -> None:
    dongle.dongle = ClientConnectionError()

    await hass.config_entries.async_setup(config_entry.entry_id)

    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert DONGLE not in caplog.text


async def test_the_address_and_the_secrets_stay_out_of_the_log(
    hass: HomeAssistant,
    dongle: FakeDongle,
    loaded_entry: MockConfigEntry,
    poll: Poll,
    caplog: pytest.LogCaptureFixture,
) -> None:
    dongle.inverters = ClientConnectionError()

    await poll()

    assert not loaded_entry.runtime_data.last_update_success
    assert HOST not in caplog.text
    assert "SECRET" not in caplog.text
