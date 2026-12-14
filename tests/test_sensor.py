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
from custom_components.solplanet_inverter.sensor import (
    BATTERY_INFO_SENSORS,
    BATTERY_SENSORS,
    DONGLE_SENSORS,
    INVERTER_INFO_SENSORS,
    INVERTER_SENSORS,
    METER_SENSORS,
    WLAN_SENSORS,
    SolplanetSensorEntityDescription,
)

from .common import (
    BATTERY,
    BATTERY_DATA,
    DONGLE,
    INVERTER,
    INVERTER_DATA,
    METER,
    METER_DATA,
    MODEL,
    SLEEPING_INVERTER_DATA,
    SSID,
    SUBMETER,
    FakeDongle,
    entity_id,
    sensor_state,
    sensor_value,
    unique_ids,
)

type Poll = Callable[[], Awaitable[None]]

STRINGS = Path(__file__).parents[1] / "custom_components" / DOMAIN / "strings.json"

DEVICE_SENSORS = {
    "dongle": (*DONGLE_SENSORS, *WLAN_SENSORS),
    "inverter": (*INVERTER_INFO_SENSORS, *INVERTER_SENSORS),
    "battery": (*BATTERY_INFO_SENSORS, *BATTERY_SENSORS),
    "meter": METER_SENSORS,
}
ALL_SENSORS = [description for sensors in DEVICE_SENSORS.values() for description in sensors]

DONGLE_STATES = {
    f"{DONGLE}_protocol_version": "V2.0",
    f"{DONGLE}_ssid": SSID,
    f"{DONGLE}_signal_strength": "-62",
}
INVERTER_STATES = {
    f"{INVERTER}_master_firmware": "V610-M",
    f"{INVERTER}_slave_firmware": "V610-S",
    f"{INVERTER}_security_firmware": "V610-T",
    f"{INVERTER}_status": "normal",
    f"{INVERTER}_error_code": "0",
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
BATTERY_STATES = {
    f"{BATTERY}_work_mode": "self_consumption",
    f"{BATTERY}_charge_limit": "100",
    f"{BATTERY}_discharge_limit": "10",
    f"{BATTERY}_status": "charging",
    f"{BATTERY}_communication_status": "normal",
    f"{BATTERY}_state_of_charge": "64",
    f"{BATTERY}_state_of_health": "98",
    f"{BATTERY}_voltage": "51.2",
    f"{BATTERY}_current": "4.8",
    f"{BATTERY}_power": "246",
    f"{BATTERY}_temperature": "22.1",
    f"{BATTERY}_charge_current_limit": "50.0",
    f"{BATTERY}_discharge_current_limit": "50.0",
    f"{BATTERY}_energy_charged": "320.0",
    f"{BATTERY}_energy_discharged": "290.0",
    f"{BATTERY}_ac_energy_charged": "12.0",
    f"{BATTERY}_ac_energy_discharged": "310.0",
    f"{BATTERY}_ac_charge_today": "0.0",
    f"{BATTERY}_ac_charge_total": "12.0",
    f"{BATTERY}_pv_power": "2400",
    f"{BATTERY}_pv_energy_today": "5.1",
    f"{BATTERY}_pv_energy_total": "840.0",
    f"{BATTERY}_eps_voltage": "230.0",
    f"{BATTERY}_eps_current": "1.2",
    f"{BATTERY}_eps_frequency": "50.0",
    f"{BATTERY}_eps_power": "276",
    f"{BATTERY}_eps_reactive_power": "10",
    f"{BATTERY}_eps_energy_today": "0.4",
    f"{BATTERY}_eps_energy_total": "9.6",
    f"{BATTERY}_eps_phase_1_voltage": "230.0",
    f"{BATTERY}_eps_phase_1_current": "1.2",
    f"{BATTERY}_eps_phase_1_power": "276",
    f"{BATTERY}_eps_phase_1_reactive_power": "10",
}
METER_STATES = {
    f"{METER}_power": "-128",
    f"{METER}_energy_import_today": "2.84",
    f"{METER}_energy_export_today": "5.12",
    f"{METER}_energy_import_total": "452.0",
    f"{METER}_energy_export_total": "600.0",
}
SUBMETER_STATES = {
    f"{SUBMETER}_power": "350",
    f"{SUBMETER}_energy_import_today": "1.2",
    f"{SUBMETER}_energy_export_today": "0.0",
    f"{SUBMETER}_energy_import_total": "231.0",
    f"{SUBMETER}_energy_export_total": "0.0",
}


def _values(hass: HomeAssistant, states: dict[str, str]) -> dict[str, str | None]:
    """Return the state of every sensor of the entry, by unique ID."""
    return {unique_id: sensor_value(hass, unique_id) for unique_id in states}


def _name(hass: HomeAssistant, unique_id: str) -> str | None:
    """Return the friendly name of the sensor with the unique ID."""
    state = sensor_state(hass, unique_id)
    return state.name if state else None


async def test_an_inverter_only_has_the_sensors_it_reports(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    expected = DONGLE_STATES | INVERTER_STATES

    assert unique_ids(hass, loaded_entry.entry_id) == set(expected)
    assert _values(hass, expected) == expected


async def test_batteries_and_meters_have_their_sensors(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle
) -> None:
    dongle.add_battery()
    dongle.add_meter(submeter=True)
    expected = DONGLE_STATES | INVERTER_STATES | BATTERY_STATES | METER_STATES | SUBMETER_STATES

    assert await hass.config_entries.async_setup(config_entry.entry_id)

    assert unique_ids(hass, config_entry.entry_id) == set(expected)
    assert _values(hass, expected) == expected


async def test_sensors_are_named_after_their_device(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle
) -> None:
    dongle.add_battery()
    dongle.add_meter(submeter=True)
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    assert _name(hass, f"{DONGLE}_signal_strength") == "Solplanet Wi-Fi stick Wi-Fi signal strength"
    assert _name(hass, f"{INVERTER}_ac_power") == f"Inverter {MODEL} AC power"
    assert _name(hass, f"{INVERTER}_security_firmware") == f"Inverter {MODEL} Security firmware"
    assert _name(hass, f"{INVERTER}_phase_1_voltage") == f"Inverter {MODEL} Phase 1 voltage"
    assert _name(hass, f"{INVERTER}_mppt_2_power") == f"Inverter {MODEL} MPPT 2 power"
    assert _name(hass, f"{BATTERY}_state_of_charge") == "Battery State of charge"
    assert _name(hass, f"{BATTERY}_eps_phase_1_current") == "Battery EPS phase 1 current"
    assert _name(hass, f"{METER}_energy_import_total") == "Energy meter Total energy imported"
    assert _name(hass, f"{SUBMETER}_power") == "Energy submeter Power"


async def test_sensors_belong_to_their_device(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle
) -> None:
    dongle.add_battery()
    dongle.add_meter(submeter=True)
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    devices = dr.async_get(hass)
    for entity in er.async_entries_for_config_entry(er.async_get(hass), config_entry.entry_id):
        device = devices.async_get(entity.device_id or "")
        assert device is not None
        ((_, identifier),) = device.identifiers
        assert entity.unique_id.startswith(f"{identifier}_")
        assert not entity.unique_id.startswith(f"{identifier}_battery_")


async def test_identity_sensors_are_diagnostic(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    entities = er.async_get(hass)
    for unique_id in (*DONGLE_STATES, f"{INVERTER}_master_firmware", f"{INVERTER}_error_code"):
        entry = entities.async_get(entity_id(hass, unique_id) or "")
        assert entry is not None
        assert entry.entity_category is EntityCategory.DIAGNOSTIC


def test_energy_sensors_qualify_for_the_energy_dashboard() -> None:
    lifetime = {"energy_total", "ac_charge_total", "pv_energy_total", "eps_energy_total"} | {
        "energy_import_total",
        "energy_export_total",
    }
    energy = [
        description
        for description in ALL_SENSORS
        if description.device_class is SensorDeviceClass.ENERGY
    ]

    assert len(energy) == 16
    for description in energy:
        assert description.native_unit_of_measurement == UnitOfEnergy.KILO_WATT_HOUR
        assert description.state_class is (
            SensorStateClass.TOTAL
            if description.key in lifetime
            else SensorStateClass.TOTAL_INCREASING
        )


@pytest.mark.parametrize("sensors", DEVICE_SENSORS.values(), ids=DEVICE_SENSORS)
def test_sensor_keys_are_unique_within_a_device(
    sensors: tuple[SolplanetSensorEntityDescription, ...],
) -> None:
    keys = [description.key for description in sensors]
    assert len(keys) == len(set(keys))


def test_every_sensor_and_every_state_has_a_name() -> None:
    names = json.loads(STRINGS.read_text(encoding="utf-8"))["entity"]["sensor"]

    assert {description.translation_key for description in ALL_SENSORS} == set(names)
    for description in ALL_SENSORS:
        translation = names[description.translation_key]
        assert set(translation.get("state", {})) == set(description.options or ())
        placeholders = description.translation_placeholders or {}
        assert ("{number}" in translation["name"]) == ("number" in placeholders)


async def test_sensors_are_unavailable_while_the_stick_is_unreachable_and_recover(
    hass: HomeAssistant, dongle: FakeDongle, loaded_entry: MockConfigEntry, poll: Poll
) -> None:
    expected = DONGLE_STATES | INVERTER_STATES
    entity_ids = {unique_id: entity_id(hass, unique_id) for unique_id in expected}

    dongle.inverters = ClientConnectionError()
    await poll()

    assert not loaded_entry.runtime_data.last_update_success
    assert set(_values(hass, expected).values()) == {STATE_UNAVAILABLE}

    dongle.inverters = {"inv": [{"isn": INVERTER, "model": MODEL, "msw": "V611-M"}]}
    dongle.inverter_data[INVERTER] = INVERTER_DATA | {"pac": 1500}
    await poll()

    assert {uid: entity_id(hass, uid) for uid in expected} == entity_ids
    assert sensor_value(hass, f"{INVERTER}_ac_power") == "1500"
    assert sensor_value(hass, f"{INVERTER}_master_firmware") == "V611-M"
    assert sensor_value(hass, f"{INVERTER}_slave_firmware") == STATE_UNKNOWN
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, INVERTER), loaded_entry.entry_id
    )
    assert device is not None
    assert device.sw_version == "V611-M"


@pytest.mark.parametrize("answer", [None, "not json", "[]"])
async def test_a_device_that_does_not_answer_is_unavailable_on_its_own(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    dongle: FakeDongle,
    poll: Poll,
    answer: str | None,
) -> None:
    dongle.add_inverter("INV2")
    dongle.add_battery()
    dongle.add_meter(submeter=True)
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    for payloads in (dongle.inverter_data, dongle.battery_data, dongle.battery_info):
        payloads[INVERTER] = answer
    dongle.wlan = dongle.meter_data = dongle.submeter_data = answer
    await poll()

    assert config_entry.runtime_data.last_update_success
    assert sensor_value(hass, "INV2_ac_power") == "2040"
    assert sensor_value(hass, f"{DONGLE}_protocol_version") == "V2.0"
    assert sensor_value(hass, f"{INVERTER}_master_firmware") == "V610-M"
    for unique_id in (
        f"{DONGLE}_ssid",
        f"{INVERTER}_ac_power",
        f"{BATTERY}_state_of_charge",
        f"{BATTERY}_work_mode",
        f"{METER}_power",
        f"{SUBMETER}_power",
    ):
        assert sensor_value(hass, unique_id) == STATE_UNAVAILABLE

    dongle.battery_data[INVERTER] = dict(BATTERY_DATA)
    dongle.meter_data = dict(METER_DATA)
    await poll()

    assert sensor_value(hass, f"{BATTERY}_state_of_charge") == "64"
    assert sensor_value(hass, f"{BATTERY}_work_mode") == STATE_UNAVAILABLE
    assert sensor_value(hass, f"{METER}_power") == "-128"


async def test_an_inverter_that_is_no_longer_listed_is_unavailable(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle, poll: Poll
) -> None:
    dongle.add_inverter("INV2")
    dongle.add_battery("INV2")
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    dongle.remove_inverter("INV2")
    await poll()

    assert sensor_value(hass, f"{INVERTER}_ac_power") == "2040"
    for unique_id in ("INV2_ac_power", "INV2_master_firmware", "INV2_battery_state_of_charge"):
        assert sensor_value(hass, unique_id) == STATE_UNAVAILABLE


async def test_sensors_of_an_inverter_that_sleeps_at_setup_are_added_when_it_wakes_up(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle, poll: Poll
) -> None:
    dongle.inverter_data[INVERTER] = dict(SLEEPING_INVERTER_DATA)
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    assert unique_ids(hass, config_entry.entry_id) == set(DONGLE_STATES) | {
        f"{INVERTER}_master_firmware",
        f"{INVERTER}_slave_firmware",
        f"{INVERTER}_security_firmware",
    }

    dongle.inverter_data[INVERTER] = dict(INVERTER_DATA)
    await poll()

    assert _values(hass, INVERTER_STATES) == INVERTER_STATES

    dongle.inverter_data[INVERTER] = dict(SLEEPING_INVERTER_DATA)
    await poll()

    assert unique_ids(hass, config_entry.entry_id) == set(DONGLE_STATES | INVERTER_STATES)
    assert sensor_value(hass, f"{INVERTER}_ac_power") == STATE_UNKNOWN
    assert sensor_value(hass, f"{INVERTER}_mppt_1_power") == STATE_UNKNOWN
    assert sensor_value(hass, f"{INVERTER}_status") == STATE_UNKNOWN


async def test_registered_sensors_are_added_while_their_inverter_sleeps(
    hass: HomeAssistant, dongle: FakeDongle, loaded_entry: MockConfigEntry
) -> None:
    dongle.inverter_data[INVERTER] = dict(SLEEPING_INVERTER_DATA)

    assert await hass.config_entries.async_reload(loaded_entry.entry_id)

    assert sensor_value(hass, f"{INVERTER}_ac_power") == STATE_UNKNOWN
    assert sensor_value(hass, f"{INVERTER}_mppt_2_power") == STATE_UNKNOWN


async def test_a_reading_that_is_not_reported_is_unknown(
    hass: HomeAssistant, dongle: FakeDongle, loaded_entry: MockConfigEntry, poll: Poll
) -> None:
    dongle.inverter_data[INVERTER] = INVERTER_DATA | {"tmp": 0x8000}
    await poll()

    assert sensor_value(hass, f"{INVERTER}_temperature") == STATE_UNKNOWN
    assert sensor_value(hass, f"{INVERTER}_ac_power") == "2040"


async def test_a_lifetime_counter_that_falls_back_to_zero_is_unknown(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle, poll: Poll
) -> None:
    dongle.add_battery()
    dongle.add_meter()
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    dongle.inverter_data[INVERTER] = INVERTER_DATA | {"eto": 0, "etd": 0, "hto": 0}
    dongle.battery_data[INVERTER] = BATTERY_DATA | {"etopv": 0, "etdpv": 0}
    dongle.meter_data = METER_DATA | {"iet": 0, "itd": 0}
    await poll()

    for unique_id in (
        f"{INVERTER}_energy_total",
        f"{INVERTER}_working_hours",
        f"{BATTERY}_pv_energy_total",
        f"{METER}_energy_import_total",
    ):
        assert sensor_value(hass, unique_id) == STATE_UNKNOWN
    assert sensor_value(hass, f"{INVERTER}_energy_today") == "0.0"
    assert sensor_value(hass, f"{BATTERY}_pv_energy_today") == "0.0"
    assert sensor_value(hass, f"{METER}_energy_import_today") == "0.0"
    assert sensor_value(hass, f"{METER}_energy_export_total") == "600.0"

    dongle.inverter_data[INVERTER] = INVERTER_DATA | {"eto": 12570}
    await poll()

    assert sensor_value(hass, f"{INVERTER}_energy_total") == "1257.0"


async def test_a_lifetime_counter_may_start_at_zero(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle, poll: Poll
) -> None:
    dongle.inverter_data[INVERTER] = INVERTER_DATA | {"eto": 0}
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    await poll()

    assert sensor_value(hass, f"{INVERTER}_energy_total") == "0.0"


async def test_sensors_are_added_once_the_inverter_reports_their_readings(
    hass: HomeAssistant, config_entry: MockConfigEntry, dongle: FakeDongle, poll: Poll
) -> None:
    dongle.inverter_data[INVERTER] = {"pac": 0}
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    assert sensor_value(hass, f"{INVERTER}_ac_power") == "0"
    assert f"{INVERTER}_mppt_1_power" not in unique_ids(hass, config_entry.entry_id)

    dongle.inverter_data[INVERTER] = INVERTER_DATA | {
        "vpv": [1000, 0xFFFF],
        "ipv": [100, 5],
        "vac": [2301, 2302, 2303],
    }
    await poll()

    assert sensor_value(hass, f"{INVERTER}_mppt_1_power") == "100.0"
    assert sensor_value(hass, f"{INVERTER}_phase_3_voltage") == "230.3"
    assert f"{INVERTER}_mppt_2_power" not in unique_ids(hass, config_entry.entry_id)
    assert f"{INVERTER}_mppt_2_current" in unique_ids(hass, config_entry.entry_id)

    dongle.inverter_data[INVERTER] = {"pac": 0}
    await poll()

    assert sensor_value(hass, f"{INVERTER}_mppt_1_power") == STATE_UNKNOWN
    assert sensor_value(hass, f"{INVERTER}_phase_3_voltage") == STATE_UNKNOWN
