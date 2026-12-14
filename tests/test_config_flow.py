"""Tests for the config, reconfigure and options flows."""

from __future__ import annotations

from typing import Any

import probatio
import pytest
from aiohttp import ClientConnectionError
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_PROTOCOL, CONF_SSL, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from pytest_homeassistant.common import MockConfigEntry

from custom_components.solplanet_inverter.config_flow import CONNECTION_SCHEMA
from custom_components.solplanet_inverter.const import CONF_INTERVAL, DOMAIN

from .common import DONGLE, DONGLE_INFO, HOST, PORT, TITLE, FakeDongle
from .conftest import ENTRY_DATA

USER_INPUT = {CONF_HOST: HOST, CONF_INTERVAL: 120}
NEW_ADDRESS = {
    CONF_HOST: "192.0.2.20",
    CONF_PROTOCOL: "https",
    CONF_PORT: 8443,
    CONF_VERIFY_SSL: True,
    CONF_INTERVAL: 30,
}
NEW_ENTRY_DATA = {
    CONF_HOST: "192.0.2.20",
    CONF_PORT: 8443,
    CONF_SSL: True,
    CONF_VERIFY_SSL: True,
}


async def _submit_user_step(hass: HomeAssistant, user_input: dict[str, Any]) -> ConfigFlowResult:
    """Start the setup flow and submit its form."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return await hass.config_entries.flow.async_configure(result["flow_id"], user_input)


async def _submit_reconfigure_step(
    hass: HomeAssistant, entry: MockConfigEntry, user_input: dict[str, Any]
) -> ConfigFlowResult:
    """Start the reconfigure flow of the entry and submit its form."""
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input)
    await hass.async_block_till_done()
    return result


async def test_user_flow_creates_an_entry_for_the_stick(
    hass: HomeAssistant, dongle: FakeDongle
) -> None:
    result = await _submit_user_step(hass, USER_INPUT)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == TITLE
    assert result["data"] == ENTRY_DATA
    assert result["options"] == {CONF_INTERVAL: 120}
    assert result["result"].unique_id == DONGLE
    assert dongle.paths()[0] == "/getdev.cgi"


async def test_user_flow_titles_a_stick_without_name(
    hass: HomeAssistant, dongle: FakeDongle
) -> None:
    dongle.dongle = {"psn": DONGLE}

    result = await _submit_user_step(hass, USER_INPUT)

    assert result["title"] == "Solplanet"


async def test_user_flow_applies_defaults_and_strips_the_host(
    hass: HomeAssistant, dongle: FakeDongle
) -> None:
    result = await _submit_user_step(hass, {CONF_HOST: f" {HOST} "})

    assert result["data"] == ENTRY_DATA
    assert result["options"] == {CONF_INTERVAL: 60}


async def test_user_flow_adds_a_stick_that_lists_no_inverter_yet(
    hass: HomeAssistant, dongle: FakeDongle
) -> None:
    dongle.inverters = {"inv": []}

    result = await _submit_user_step(hass, USER_INPUT)

    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    ("user_input", "attempts", "data"),
    [
        (
            {},
            [f"http://{HOST}:8484", f"https://{HOST}"],
            {CONF_PORT: 443, CONF_SSL: True, CONF_VERIFY_SSL: False},
        ),
        (
            {CONF_PORT: 8443, CONF_VERIFY_SSL: True},
            [f"http://{HOST}:8443", f"https://{HOST}:8443"],
            {CONF_PORT: 8443, CONF_SSL: True, CONF_VERIFY_SSL: True},
        ),
        (
            {CONF_PROTOCOL: "https"},
            [f"https://{HOST}"],
            {CONF_PORT: 443, CONF_SSL: True, CONF_VERIFY_SSL: False},
        ),
    ],
)
async def test_user_flow_finds_a_stick_that_only_answers_over_https(
    hass: HomeAssistant,
    dongle: FakeDongle,
    user_input: dict[str, Any],
    attempts: list[str],
    data: dict[str, Any],
) -> None:
    dongle.schemes = {"https"}

    result = await _submit_user_step(hass, USER_INPUT | user_input)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_HOST: HOST} | data
    assert [str(url.origin()) for url in dongle.requests[: len(attempts)]] == attempts


async def test_user_flow_keeps_to_the_chosen_protocol(
    hass: HomeAssistant, dongle: FakeDongle
) -> None:
    result = await _submit_user_step(hass, USER_INPUT | {CONF_PROTOCOL: "http", CONF_PORT: 80})

    assert result["data"] == ENTRY_DATA | {CONF_PORT: 80}
    assert {str(url.origin()) for url in dongle.requests} == {f"http://{HOST}"}


async def test_user_flow_only_verifies_certificates_of_https(
    hass: HomeAssistant, dongle: FakeDongle
) -> None:
    result = await _submit_user_step(hass, USER_INPUT | {CONF_VERIFY_SSL: True})

    assert result["data"] == ENTRY_DATA


async def test_user_flow_aborts_for_a_configured_stick_at_any_address(
    hass: HomeAssistant, dongle: FakeDongle, config_entry: MockConfigEntry
) -> None:
    result = await _submit_user_step(hass, NEW_ADDRESS)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert config_entry.data == ENTRY_DATA


@pytest.mark.parametrize(
    ("identity", "error"),
    [
        (ClientConnectionError(), "cannot_connect"),
        (TimeoutError(), "cannot_connect"),
        (None, "invalid_response"),
        ({"unexpected": "payload"}, "invalid_response"),
        ("not json", "invalid_response"),
        (RuntimeError("bug"), "unknown"),
    ],
)
async def test_user_flow_reports_errors_and_recovers(
    hass: HomeAssistant, dongle: FakeDongle, identity: Any, error: str
) -> None:
    dongle.dongle = identity
    result = await _submit_user_step(hass, USER_INPUT)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    dongle.dongle = dict(DONGLE_INFO)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    "user_input",
    [
        {CONF_HOST: ""},
        {CONF_HOST: "http://stick"},
        {CONF_HOST: "stick/path"},
        {CONF_HOST: "user@stick"},
        {CONF_HOST: "x" * 254},
        {CONF_HOST: HOST, CONF_PORT: 0},
        {CONF_HOST: HOST, CONF_PORT: 65536},
        {CONF_HOST: HOST, CONF_PROTOCOL: "ftp"},
        {CONF_HOST: HOST, CONF_INTERVAL: 29},
        {CONF_HOST: HOST, CONF_INTERVAL: 86401},
    ],
)
async def test_user_flow_rejects_invalid_input(
    hass: HomeAssistant, dongle: FakeDongle, user_input: dict[str, Any]
) -> None:
    with pytest.raises(InvalidData):
        await _submit_user_step(hass, user_input)
    assert not dongle.requests


@pytest.mark.parametrize("host", ["192.168.1.20", "stick.local", "2001:db8::1"])
def test_schema_accepts_hostnames_and_ip_literals(host: str) -> None:
    assert CONNECTION_SCHEMA({CONF_HOST: host})[CONF_HOST] == host


@pytest.mark.parametrize("interval", [30, 86400, "45"])
def test_schema_accepts_interval_bounds(interval: int | str) -> None:
    validated = CONNECTION_SCHEMA({CONF_HOST: HOST, CONF_INTERVAL: interval})
    assert validated[CONF_INTERVAL] == int(interval)


def test_schema_requires_a_host() -> None:
    with pytest.raises(probatio.Invalid):
        CONNECTION_SCHEMA({})


async def test_reconfigure_shows_the_settings_of_the_entry(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    result = await loaded_entry.start_reconfigure_flow(hass)

    assert result["data_schema"] is not None
    suggested = {
        str(key): key.description["suggested_value"]
        for key in result["data_schema"].schema
        if key.description
    }
    assert suggested == {
        CONF_HOST: HOST,
        CONF_PROTOCOL: "http",
        CONF_PORT: PORT,
        CONF_VERIFY_SSL: False,
        CONF_INTERVAL: 60,
    }


async def test_reconfigure_moves_the_entry_to_a_new_address(
    hass: HomeAssistant, dongle: FakeDongle, loaded_entry: MockConfigEntry
) -> None:
    result = await _submit_reconfigure_step(hass, loaded_entry, NEW_ADDRESS)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert loaded_entry.data == NEW_ENTRY_DATA
    assert loaded_entry.options == {CONF_INTERVAL: 30}
    assert (loaded_entry.unique_id, loaded_entry.title) == (DONGLE, TITLE)
    assert loaded_entry.state is ConfigEntryState.LOADED
    assert str(dongle.requests[-1].origin()) == "https://192.0.2.20:8443"
    assert loaded_entry.runtime_data.update_interval.total_seconds() == 30


async def test_reconfigure_keeps_the_address_when_only_the_interval_changes(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    result = await _submit_reconfigure_step(
        hass,
        loaded_entry,
        {CONF_HOST: HOST, CONF_PROTOCOL: "http", CONF_PORT: PORT, CONF_INTERVAL: 300},
    )

    assert result["reason"] == "reconfigure_successful"
    assert loaded_entry.data == ENTRY_DATA
    assert loaded_entry.options == {CONF_INTERVAL: 300}


async def test_reconfigure_refuses_the_address_of_another_stick(
    hass: HomeAssistant, dongle: FakeDongle, loaded_entry: MockConfigEntry
) -> None:
    dongle.dongle = DONGLE_INFO | {"psn": "STICK2"}

    result = await _submit_reconfigure_step(hass, loaded_entry, NEW_ADDRESS)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_device"
    assert loaded_entry.data == ENTRY_DATA
    assert loaded_entry.unique_id == DONGLE


@pytest.mark.parametrize(
    ("identity", "error"),
    [(ClientConnectionError(), "cannot_connect"), ({"nam": "no serial"}, "invalid_response")],
)
async def test_reconfigure_reports_errors_and_changes_nothing(
    hass: HomeAssistant,
    dongle: FakeDongle,
    loaded_entry: MockConfigEntry,
    identity: Any,
    error: str,
) -> None:
    dongle.dongle = identity

    result = await _submit_reconfigure_step(hass, loaded_entry, NEW_ADDRESS)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}
    assert loaded_entry.data == ENTRY_DATA
    assert loaded_entry.options == {CONF_INTERVAL: 60}


async def test_options_flow_changes_the_polling_interval(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    result = await hass.config_entries.options.async_init(loaded_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_INTERVAL: 86400}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert loaded_entry.options == {CONF_INTERVAL: 86400}
    assert loaded_entry.runtime_data.update_interval.total_seconds() == 86400
