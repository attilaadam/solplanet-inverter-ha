"""Tests for the config entry diagnostics."""

from __future__ import annotations

import json

from aiohttp import ClientConnectionError
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.diagnostics import get_diagnostics_for_config_entry
from pytest_homeassistant.typing import ClientSessionGenerator

from .common import (
    BATTERY_DATA,
    BATTERY_INFO,
    DONGLE,
    DONGLE_INFO,
    HOST,
    INVERTER,
    INVERTER_DATA,
    METER_INFO,
    MODEL,
    SECRETS,
    SSID,
    FakeDongle,
)

ENTRY = {
    "entry": {"host": "**REDACTED**", "port": 8484, "ssl": False, "verify_ssl": False},
    "options": {"interval": 60},
}


async def test_diagnostics_report_health_without_site_data(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    dongle: FakeDongle,
    config_entry: MockConfigEntry,
) -> None:
    dongle.add_battery()
    dongle.add_meter()
    dongle.inverter_data[INVERTER] = INVERTER_DATA | {"tmp": 0x8000}
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, config_entry)

    assert diagnostics.keys() == {"entry", "options", "state", "coordinator"}
    assert diagnostics | ENTRY == diagnostics
    assert diagnostics["state"] == "loaded"
    health = diagnostics["coordinator"]
    assert health["last_update_success"] is True
    assert health["dongle"] == dict.fromkeys(
        (
            "serial_number",
            "name",
            "model",
            "manufacturer",
            "hardware_version",
            "software_version",
            "protocol_version",
        ),
        True,
    )
    assert health["wlan"] == {"ssid": True, "signal_strength": True}
    (inverter,) = health["inverters"]
    assert inverter["info"]["security_firmware"] is True
    assert (
        inverter["data"]
        | {
            "ac_power": True,
            "temperature": False,
            "phase_voltage": 1,
            "phase_power": 3,
            "mppt_power": 2,
        }
        == inverter["data"]
    )
    (battery,) = health["batteries"]
    assert battery["info"]["work_mode"] is True
    assert battery["data"]["state_of_charge"] is True
    assert health["meter"]["energy_import_total"] is True
    assert health["submeter"] is None

    exported = json.dumps(diagnostics)
    site_data = [HOST, DONGLE, INVERTER, MODEL, SSID, "2040", *SECRETS]
    site_data += [str(value) for value in DONGLE_INFO.values() if isinstance(value, str)]
    site_data += [BATTERY_INFO["isn"], METER_INFO["sn"], str(BATTERY_DATA["vb"])]
    for secret in site_data:
        assert str(secret) not in exported


async def test_diagnostics_after_a_failed_poll(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    dongle: FakeDongle,
    loaded_entry: MockConfigEntry,
) -> None:
    dongle.inverters = ClientConnectionError()
    await loaded_entry.runtime_data.async_refresh()

    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, loaded_entry)

    assert diagnostics["coordinator"]["last_update_success"] is False


async def test_diagnostics_of_a_stick_without_devices(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    dongle: FakeDongle,
    config_entry: MockConfigEntry,
) -> None:
    dongle.inverters = {"inv": []}
    dongle.wlan = None
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    health = (await get_diagnostics_for_config_entry(hass, hass_client, config_entry))[
        "coordinator"
    ]

    assert (health["wlan"], health["inverters"], health["batteries"]) == (None, [], [])
    assert (health["meter"], health["submeter"]) == (None, None)


async def test_diagnostics_of_an_entry_that_failed_to_set_up(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    dongle: FakeDongle,
    config_entry: MockConfigEntry,
) -> None:
    dongle.dongle = ClientConnectionError()
    assert not await hass.config_entries.async_setup(config_entry.entry_id)

    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, config_entry)

    assert diagnostics == ENTRY | {"state": "setup_retry"}
