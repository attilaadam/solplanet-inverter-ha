"""Tests for the sensors of the inverter: values, names and availability."""

from __future__ import annotations

from aiohttp import ClientConnectionError
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.solplanet_inverter.const import DOMAIN
from custom_components.solplanet_inverter.sensor import INVERTER_SENSORS

from .common import (
    INVERTER,
    INVERTER_DATA,
    MODEL,
    FakeInverter,
    entity_id,
    sensor_state,
    sensor_value,
)

EXPECTED_STATES = {
    f"{INVERTER}_ac_power": "2040",
    f"{INVERTER}_energy_total": "1256.0",
    f"{INVERTER}_energy_today": "24.3",
    f"{INVERTER}_frequency": "50.01",
    f"{INVERTER}_temperature": "31.5",
    f"{INVERTER}_power_factor": "0.99",
    f"{INVERTER}_working_hours": "1200",
    f"{INVERTER}_mppt_1_power": "189.8",
    f"{INVERTER}_mppt_2_power": "178.56",
}


def _unique_ids(hass: HomeAssistant, entry: MockConfigEntry) -> set[str]:
    return {
        entity.unique_id
        for entity in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    }


async def test_every_sensor_reports_its_scaled_value(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    assert _unique_ids(hass, loaded_entry) == set(EXPECTED_STATES)
    assert {uid: sensor_value(hass, uid) for uid in EXPECTED_STATES} == EXPECTED_STATES


async def test_sensors_are_named_after_the_inverter(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    def name(unique_id: str) -> str | None:
        state = sensor_state(hass, unique_id)
        return state.name if state else None

    assert name(f"{INVERTER}_ac_power") == f"{MODEL} AC power"
    assert name(f"{INVERTER}_energy_total") == f"{MODEL} Total energy produced"
    assert name(f"{INVERTER}_mppt_2_power") == f"{MODEL} MPPT 2 power"


async def test_sensors_belong_to_the_inverter(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    inverter = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, INVERTER), loaded_entry.entry_id
    )
    assert inverter is not None
    entities = er.async_entries_for_config_entry(er.async_get(hass), loaded_entry.entry_id)
    assert {entity.device_id for entity in entities} == {inverter.id}


def test_energy_sensors_qualify_for_the_energy_dashboard() -> None:
    energy = {
        description.key: description.state_class
        for description in INVERTER_SENSORS
        if description.device_class is SensorDeviceClass.ENERGY
    }
    assert energy == {
        "energy_total": SensorStateClass.TOTAL,
        "energy_today": SensorStateClass.TOTAL_INCREASING,
    }
    for description in INVERTER_SENSORS:
        if description.key in energy:
            assert description.native_unit_of_measurement == UnitOfEnergy.KILO_WATT_HOUR


def test_sensor_keys_are_unique() -> None:
    keys = [description.key for description in INVERTER_SENSORS]
    assert len(keys) == len(set(keys))


async def test_sensors_are_unavailable_while_the_inverter_is_unreachable_and_recover(
    hass: HomeAssistant, inverter: FakeInverter, loaded_entry: MockConfigEntry
) -> None:
    entity_ids = {unique_id: entity_id(hass, unique_id) for unique_id in EXPECTED_STATES}

    inverter.data[INVERTER] = ClientConnectionError()
    await loaded_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert not loaded_entry.runtime_data.last_update_success
    assert {sensor_value(hass, unique_id) for unique_id in EXPECTED_STATES} == {STATE_UNAVAILABLE}

    inverter.data[INVERTER] = INVERTER_DATA | {"pac": 1500}
    await loaded_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert {uid: entity_id(hass, uid) for uid in EXPECTED_STATES} == entity_ids
    assert sensor_value(hass, f"{INVERTER}_ac_power") == "1500"


async def test_sensors_are_unavailable_after_an_unexpected_answer(
    hass: HomeAssistant, inverter: FakeInverter, loaded_entry: MockConfigEntry
) -> None:
    inverter.data[INVERTER] = "not json"
    await loaded_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert sensor_value(hass, f"{INVERTER}_ac_power") == STATE_UNAVAILABLE


async def test_a_reading_that_is_not_reported_is_unknown(
    hass: HomeAssistant, inverter: FakeInverter, loaded_entry: MockConfigEntry
) -> None:
    inverter.data[INVERTER] = INVERTER_DATA | {"tmp": 0x8000}
    await loaded_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert sensor_value(hass, f"{INVERTER}_temperature") == STATE_UNKNOWN
    assert sensor_value(hass, f"{INVERTER}_ac_power") == "2040"


async def test_mppt_sensors_are_added_once_the_inverter_reports_the_inputs(
    hass: HomeAssistant, config_entry: MockConfigEntry, inverter: FakeInverter
) -> None:
    inverter.data[INVERTER] = {"pac": 0}
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    assert sensor_value(hass, f"{INVERTER}_ac_power") == "0"
    assert f"{INVERTER}_mppt_1_power" not in _unique_ids(hass, config_entry)

    inverter.data[INVERTER] = INVERTER_DATA | {"vpv": [1000, 0xFFFF], "ipv": [100, 5]}
    await config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert sensor_value(hass, f"{INVERTER}_mppt_1_power") == "100.0"
    assert sensor_value(hass, f"{INVERTER}_mppt_2_power") == STATE_UNKNOWN
    assert f"{INVERTER}_mppt_3_power" not in _unique_ids(hass, config_entry)

    inverter.data[INVERTER] = {"pac": 0}
    await config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert sensor_value(hass, f"{INVERTER}_mppt_1_power") == STATE_UNKNOWN
