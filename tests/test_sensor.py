"""Tests for the sensors: values, names, availability and when they are added."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest
from aiohttp import ClientConnectionError
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, EntityCategory, UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.solplanet_inverter.const import DOMAIN
from custom_components.solplanet_inverter.models import INVERTER_ERRORS
from custom_components.solplanet_inverter.sensor import INVERTER_INFO_SENSORS, INVERTER_SENSORS

from .common import (
    INVERTER,
    INVERTER_DATA,
    MODEL,
    SLEEPING_INVERTER_DATA,
    FakeLocalApi,
    entity_id,
    sensor_state,
    sensor_value,
    unique_ids,
)

type Poll = Callable[[], Awaitable[None]]

STRINGS = Path(__file__).parents[1] / "custom_components" / DOMAIN / "strings.json"

ALL_SENSORS = [*INVERTER_INFO_SENSORS, *INVERTER_SENSORS]

FIRMWARE_STATES = {
    f"{INVERTER}_master_firmware": "V610-M",
    f"{INVERTER}_slave_firmware": "V610-S",
    f"{INVERTER}_security_firmware": "V610-T",
}
INVERTER_STATES = {
    **FIRMWARE_STATES,
    f"{INVERTER}_status": "normal",
    f"{INVERTER}_error": "no_error",
    f"{INVERTER}_warning_code": "0",
    f"{INVERTER}_ac_power": "2040",
    f"{INVERTER}_apparent_power": "2050",
    f"{INVERTER}_reactive_power": "120",
    f"{INVERTER}_energy_total": "1256.0",
    f"{INVERTER}_energy_today": "24.3",
    f"{INVERTER}_frequency": "50.01",
    f"{INVERTER}_temperature": "31.5",
    f"{INVERTER}_power_factor": "0.99",
    f"{INVERTER}_working_hours": "1200",
    f"{INVERTER}_phase_1_voltage": "230.1",
    f"{INVERTER}_phase_1_current": "2.7",
    f"{INVERTER}_phase_1_power": "2040",
    f"{INVERTER}_phase_1_reactive_power": "120",
    f"{INVERTER}_mppt_1_voltage": "365.0",
    f"{INVERTER}_mppt_1_current": "0.52",
    f"{INVERTER}_mppt_1_power": "189.8",
    f"{INVERTER}_mppt_2_voltage": "372.0",
    f"{INVERTER}_mppt_2_current": "0.48",
    f"{INVERTER}_mppt_2_power": "178.56",
}


def _values(hass: HomeAssistant, states: dict[str, str]) -> dict[str, str | None]:
    """Return the state of every sensor of the entry, by unique ID."""
    return {unique_id: sensor_value(hass, unique_id) for unique_id in states}


def _name(hass: HomeAssistant, unique_id: str) -> str | None:
    """Return the friendly name of the sensor with the unique ID."""
    state = sensor_state(hass, unique_id)
    return state.name if state else None


async def test_the_inverter_has_only_its_own_sensors(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    assert unique_ids(hass, loaded_entry.entry_id) == set(INVERTER_STATES)
    assert _values(hass, INVERTER_STATES) == INVERTER_STATES


async def test_sensors_are_named_after_the_inverter(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    assert _name(hass, f"{INVERTER}_ac_power") == f"Inverter {MODEL} AC power"
    assert _name(hass, f"{INVERTER}_security_firmware") == f"Inverter {MODEL} Security firmware"
    assert _name(hass, f"{INVERTER}_phase_1_voltage") == f"Inverter {MODEL} Phase 1 voltage"
    assert _name(hass, f"{INVERTER}_mppt_2_power") == f"Inverter {MODEL} MPPT 2 power"
    assert _name(hass, f"{INVERTER}_error") == f"Inverter {MODEL} Error"


async def test_every_sensor_belongs_to_the_inverter(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    inverter = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, INVERTER), loaded_entry.entry_id
    )
    assert inverter is not None

    for entity in er.async_entries_for_config_entry(er.async_get(hass), loaded_entry.entry_id):
        assert entity.device_id == inverter.id
        assert entity.unique_id.startswith(f"{INVERTER}_")


async def test_firmware_and_warning_sensors_are_diagnostic(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    entities = er.async_get(hass)
    for unique_id in (*FIRMWARE_STATES, f"{INVERTER}_warning_code"):
        entry = entities.async_get(entity_id(hass, unique_id) or "")
        assert entry is not None
        assert entry.entity_category is EntityCategory.DIAGNOSTIC


async def test_status_and_error_are_primary_sensors(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    entities = er.async_get(hass)
    for unique_id in (f"{INVERTER}_status", f"{INVERTER}_error"):
        entry = entities.async_get(entity_id(hass, unique_id) or "")
        assert entry is not None
        assert entry.entity_category is None


async def test_the_error_is_shown_as_text_with_every_possible_state(
    hass: HomeAssistant, api: FakeLocalApi, loaded_entry: MockConfigEntry, poll: Poll
) -> None:
    api.inverter_data[INVERTER] = INVERTER_DATA | {"flg": 2, "err": 35}
    await poll()

    state = sensor_state(hass, f"{INVERTER}_error")
    assert state is not None
    assert state.state == "grid_lost"
    assert state.attributes["device_class"] == SensorDeviceClass.ENUM
    assert state.attributes["options"] == list(INVERTER_ERRORS)
    assert sensor_value(hass, f"{INVERTER}_status") == "fault"

    api.inverter_data[INVERTER] = INVERTER_DATA | {"err": 12}
    await poll()

    assert sensor_value(hass, f"{INVERTER}_error") == "unknown_error"


def test_energy_sensors_qualify_for_the_energy_dashboard() -> None:
    energy = {
        description.key: description
        for description in ALL_SENSORS
        if description.device_class is SensorDeviceClass.ENERGY
    }

    assert set(energy) == {"energy_total", "energy_today"}
    for description in energy.values():
        assert description.native_unit_of_measurement == UnitOfEnergy.KILO_WATT_HOUR
    assert energy["energy_total"].state_class is SensorStateClass.TOTAL
    assert energy["energy_today"].state_class is SensorStateClass.TOTAL_INCREASING


def test_sensor_keys_are_unique() -> None:
    keys = [description.key for description in ALL_SENSORS]
    assert len(keys) == len(set(keys))


def test_every_sensor_and_every_state_has_a_name() -> None:
    names = json.loads(STRINGS.read_text(encoding="utf-8"))["entity"]["sensor"]

    assert {description.translation_key for description in ALL_SENSORS} == set(names)
    for description in ALL_SENSORS:
        translation = names[description.translation_key]
        assert set(translation.get("state", {})) == set(description.options or ())
        placeholders = description.translation_placeholders or {}
        assert ("{number}" in translation["name"]) == ("number" in placeholders)


async def test_sensors_are_unavailable_while_the_inverter_is_unreachable_and_recover(
    hass: HomeAssistant, api: FakeLocalApi, loaded_entry: MockConfigEntry, poll: Poll
) -> None:
    expected = INVERTER_STATES
    entity_ids = {unique_id: entity_id(hass, unique_id) for unique_id in expected}

    api.inverters = ClientConnectionError()
    await poll()

    assert not loaded_entry.runtime_data.last_update_success
    assert set(_values(hass, expected).values()) == {STATE_UNAVAILABLE}

    api.inverters = {"inv": [{"isn": INVERTER, "model": MODEL, "msw": "V611-M"}]}
    api.inverter_data[INVERTER] = INVERTER_DATA | {"pac": 1500}
    await poll()

    assert {uid: entity_id(hass, uid) for uid in expected} == entity_ids
    assert sensor_value(hass, f"{INVERTER}_ac_power") == "1500"
    assert sensor_value(hass, f"{INVERTER}_master_firmware") == "V611-M"
    assert sensor_value(hass, f"{INVERTER}_slave_firmware") == STATE_UNKNOWN
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, INVERTER), loaded_entry.entry_id
    )
    assert device is not None
    assert device.sw_version == "Master: V611-M"


@pytest.mark.parametrize("answer", [None, "not json", "[]"])
async def test_telemetry_the_inverter_does_not_answer_for_is_unavailable_on_its_own(
    hass: HomeAssistant,
    api: FakeLocalApi,
    loaded_entry: MockConfigEntry,
    poll: Poll,
    answer: str | None,
) -> None:
    api.inverter_data[INVERTER] = answer
    await poll()

    assert loaded_entry.runtime_data.last_update_success
    assert sensor_value(hass, f"{INVERTER}_master_firmware") == "V610-M"
    assert sensor_value(hass, f"{INVERTER}_ac_power") == STATE_UNAVAILABLE
    assert sensor_value(hass, f"{INVERTER}_error") == STATE_UNAVAILABLE

    api.inverter_data[INVERTER] = dict(INVERTER_DATA)
    await poll()

    assert sensor_value(hass, f"{INVERTER}_ac_power") == "2040"


@pytest.mark.parametrize("listed", [[], ["INV2"], ["INV2", "INV3"]])
async def test_an_inverter_that_is_no_longer_listed_is_unavailable(
    hass: HomeAssistant,
    api: FakeLocalApi,
    loaded_entry: MockConfigEntry,
    poll: Poll,
    listed: list[str],
) -> None:
    expected = INVERTER_STATES
    api.inverters = {"inv": [{"isn": serial_number} for serial_number in listed]}
    await poll()

    assert not loaded_entry.runtime_data.last_update_success
    assert set(_values(hass, expected).values()) == {STATE_UNAVAILABLE}

    api.inverters["inv"].append({"isn": INVERTER})
    await poll()

    assert sensor_value(hass, f"{INVERTER}_ac_power") == "2040"


async def test_sensors_of_an_inverter_that_sleeps_at_setup_are_added_when_it_wakes_up(
    hass: HomeAssistant, config_entry: MockConfigEntry, api: FakeLocalApi, poll: Poll
) -> None:
    api.inverter_data[INVERTER] = dict(SLEEPING_INVERTER_DATA)
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    assert unique_ids(hass, config_entry.entry_id) == set(FIRMWARE_STATES)

    api.inverter_data[INVERTER] = dict(INVERTER_DATA)
    await poll()

    assert _values(hass, INVERTER_STATES) == INVERTER_STATES

    api.inverter_data[INVERTER] = dict(SLEEPING_INVERTER_DATA)
    await poll()

    assert unique_ids(hass, config_entry.entry_id) == set(INVERTER_STATES)
    assert sensor_value(hass, f"{INVERTER}_ac_power") == STATE_UNKNOWN
    assert sensor_value(hass, f"{INVERTER}_mppt_1_power") == STATE_UNKNOWN
    assert sensor_value(hass, f"{INVERTER}_status") == STATE_UNKNOWN


async def test_registered_sensors_are_added_while_their_inverter_sleeps(
    hass: HomeAssistant, api: FakeLocalApi, loaded_entry: MockConfigEntry
) -> None:
    api.inverter_data[INVERTER] = dict(SLEEPING_INVERTER_DATA)

    assert await hass.config_entries.async_reload(loaded_entry.entry_id)

    assert sensor_value(hass, f"{INVERTER}_ac_power") == STATE_UNKNOWN
    assert sensor_value(hass, f"{INVERTER}_mppt_2_power") == STATE_UNKNOWN


async def test_a_reading_that_is_not_reported_is_unknown(
    hass: HomeAssistant, api: FakeLocalApi, loaded_entry: MockConfigEntry, poll: Poll
) -> None:
    api.inverter_data[INVERTER] = INVERTER_DATA | {"tmp": 0x8000}
    await poll()

    assert sensor_value(hass, f"{INVERTER}_temperature") == STATE_UNKNOWN
    assert sensor_value(hass, f"{INVERTER}_ac_power") == "2040"


async def test_a_lifetime_counter_that_falls_back_to_zero_is_unknown(
    hass: HomeAssistant, api: FakeLocalApi, loaded_entry: MockConfigEntry, poll: Poll
) -> None:
    api.inverter_data[INVERTER] = INVERTER_DATA | {"eto": 0, "etd": 0, "hto": 0}
    await poll()

    assert sensor_value(hass, f"{INVERTER}_energy_total") == STATE_UNKNOWN
    assert sensor_value(hass, f"{INVERTER}_working_hours") == STATE_UNKNOWN
    assert sensor_value(hass, f"{INVERTER}_energy_today") == "0.0"

    api.inverter_data[INVERTER] = INVERTER_DATA | {"eto": 12570}
    await poll()

    assert sensor_value(hass, f"{INVERTER}_energy_total") == "1257.0"


async def test_a_lifetime_counter_may_start_at_zero(
    hass: HomeAssistant, config_entry: MockConfigEntry, api: FakeLocalApi, poll: Poll
) -> None:
    api.inverter_data[INVERTER] = INVERTER_DATA | {"eto": 0}
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    await poll()

    assert sensor_value(hass, f"{INVERTER}_energy_total") == "0.0"


async def test_sensors_are_added_once_the_inverter_reports_their_readings(
    hass: HomeAssistant, config_entry: MockConfigEntry, api: FakeLocalApi, poll: Poll
) -> None:
    api.inverter_data[INVERTER] = {"pac": 0}
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    assert sensor_value(hass, f"{INVERTER}_ac_power") == "0"
    assert f"{INVERTER}_mppt_1_power" not in unique_ids(hass, config_entry.entry_id)

    api.inverter_data[INVERTER] = INVERTER_DATA | {
        "vpv": [1000, 0xFFFF],
        "ipv": [100, 5],
        "vac": [2301, 2302, 2303],
    }
    await poll()

    assert sensor_value(hass, f"{INVERTER}_mppt_1_power") == "100.0"
    assert sensor_value(hass, f"{INVERTER}_phase_3_voltage") == "230.3"
    assert f"{INVERTER}_mppt_2_power" not in unique_ids(hass, config_entry.entry_id)
    assert f"{INVERTER}_mppt_2_current" in unique_ids(hass, config_entry.entry_id)

    api.inverter_data[INVERTER] = {"pac": 0}
    await poll()

    assert sensor_value(hass, f"{INVERTER}_mppt_1_power") == STATE_UNKNOWN
    assert sensor_value(hass, f"{INVERTER}_phase_3_voltage") == STATE_UNKNOWN
