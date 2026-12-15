"""Tests for the config entry diagnostics."""

from __future__ import annotations

import json

from aiohttp import ClientConnectionError
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.diagnostics import get_diagnostics_for_config_entry
from pytest_homeassistant.typing import ClientSessionGenerator

from .common import (
    DONGLE,
    DONGLE_INFO,
    HOST,
    INVERTER,
    INVERTER_DATA,
    MODEL,
    SECRETS,
    SSID,
    FakeDongle,
)

ENTRY = {"entry": {"host": "**REDACTED**"}, "options": {"interval": 60}}


async def test_diagnostics_report_health_without_site_data(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    dongle: FakeDongle,
    config_entry: MockConfigEntry,
) -> None:
    dongle.inverter_data[INVERTER] = INVERTER_DATA | {"tmp": 0x8000}
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, config_entry)

    assert diagnostics.keys() == {"entry", "options", "state", "coordinator"}
    assert diagnostics | ENTRY == diagnostics
    assert diagnostics["state"] == "loaded"
    health = diagnostics["coordinator"]
    assert health.keys() == {"last_update_success", "inverter", "telemetry", "dongle", "wlan"}
    assert health["last_update_success"] is True
    assert health["inverter"] == dict.fromkeys(
        ("serial_number", "model", "master_firmware", "slave_firmware", "security_firmware"), True
    )
    assert (
        health["telemetry"]
        | {
            "ac_power": True,
            "temperature": False,
            "phase_voltage": 1,
            "phase_power": 3,
            "mppt_power": 2,
        }
        == health["telemetry"]
    )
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

    exported = json.dumps(diagnostics)
    site_data = [HOST, DONGLE, INVERTER, MODEL, SSID, "2040", *SECRETS]
    site_data += [str(value) for value in DONGLE_INFO.values() if isinstance(value, str)]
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


async def test_diagnostics_of_an_inverter_that_is_all_the_stick_answers_for(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    dongle: FakeDongle,
    config_entry: MockConfigEntry,
) -> None:
    dongle.dongle = dongle.wlan = dongle.inverter_data[INVERTER] = None
    assert await hass.config_entries.async_setup(config_entry.entry_id)

    health = (await get_diagnostics_for_config_entry(hass, hass_client, config_entry))[
        "coordinator"
    ]

    assert health["inverter"]["serial_number"] is True
    assert (health["telemetry"], health["dongle"], health["wlan"]) == (None, None, None)


async def test_diagnostics_of_an_entry_that_failed_to_set_up(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    dongle: FakeDongle,
    config_entry: MockConfigEntry,
) -> None:
    dongle.inverters = ClientConnectionError()
    assert not await hass.config_entries.async_setup(config_entry.entry_id)

    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, config_entry)

    assert diagnostics == ENTRY | {"state": "setup_retry"}
