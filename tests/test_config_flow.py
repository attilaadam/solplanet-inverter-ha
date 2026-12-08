"""Tests for the config, reconfigure and options flows."""

from __future__ import annotations

from typing import Any

import probatio
import pytest
from aiohttp import ClientConnectionError
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from pytest_homeassistant.common import MockConfigEntry

from custom_components.solplanet_inverter.config_flow import CONNECTION_SCHEMA
from custom_components.solplanet_inverter.const import CONF_INTERVAL, DOMAIN

from .common import HOST, INVERTER, PORT, TITLE, FakeInverter, inverter_item

USER_INPUT = {CONF_HOST: HOST, CONF_PORT: PORT, CONF_INTERVAL: 120}
NEW_ADDRESS = {CONF_HOST: "192.0.2.20", CONF_PORT: 8485, CONF_INTERVAL: 30}


async def _submit_user_step(hass: HomeAssistant, user_input: dict[str, Any]) -> ConfigFlowResult:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return await hass.config_entries.flow.async_configure(result["flow_id"], user_input)


async def _submit_reconfigure_step(
    hass: HomeAssistant, entry: MockConfigEntry, user_input: dict[str, Any]
) -> ConfigFlowResult:
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input)
    await hass.async_block_till_done()
    return result


async def test_user_flow_creates_an_entry_for_the_inverter(
    hass: HomeAssistant, inverter: FakeInverter
) -> None:
    result = await _submit_user_step(hass, USER_INPUT)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == TITLE
    assert result["data"] == {CONF_HOST: HOST, CONF_PORT: PORT}
    assert result["options"] == {CONF_INTERVAL: 120}
    assert result["result"].unique_id == INVERTER


async def test_user_flow_titles_an_inverter_without_model(
    hass: HomeAssistant, inverter: FakeInverter
) -> None:
    inverter.identity = {"inv": [inverter_item(model=None)]}

    result = await _submit_user_step(hass, USER_INPUT)

    assert result["title"] == f"Solplanet ({INVERTER})"


async def test_user_flow_applies_defaults_and_strips_the_host(
    hass: HomeAssistant, inverter: FakeInverter
) -> None:
    result = await _submit_user_step(hass, {CONF_HOST: f" {HOST} "})

    assert result["data"] == {CONF_HOST: HOST, CONF_PORT: 8484}
    assert result["options"] == {CONF_INTERVAL: 60}


async def test_user_flow_aborts_for_a_configured_inverter_at_any_address(
    hass: HomeAssistant, inverter: FakeInverter, config_entry: MockConfigEntry
) -> None:
    result = await _submit_user_step(hass, NEW_ADDRESS)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert config_entry.data[CONF_HOST] == HOST


async def test_user_flow_fails_for_an_address_with_several_inverters(
    hass: HomeAssistant, inverter: FakeInverter
) -> None:
    inverter.add_inverter("INV2")

    result = await _submit_user_step(hass, USER_INPUT)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "multiple_inverters"
    assert not hass.config_entries.async_entries(DOMAIN)


@pytest.mark.parametrize(
    ("identity", "error"),
    [
        (ClientConnectionError(), "cannot_connect"),
        (None, "cannot_connect"),
        ({"unexpected": "payload"}, "invalid_response"),
        ({"inv": []}, "no_inverter"),
        (RuntimeError("bug"), "unknown"),
    ],
)
async def test_user_flow_reports_errors_and_recovers(
    hass: HomeAssistant, inverter: FakeInverter, identity: Any, error: str
) -> None:
    inverter.identity = identity
    result = await _submit_user_step(hass, USER_INPUT)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    inverter.identity = {"inv": [inverter_item()]}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    "user_input",
    [
        {CONF_HOST: ""},
        {CONF_HOST: "http://inverter"},
        {CONF_HOST: "inverter/path"},
        {CONF_HOST: "user@inverter"},
        {CONF_HOST: "x" * 254},
        {CONF_HOST: HOST, CONF_PORT: 0},
        {CONF_HOST: HOST, CONF_PORT: 65536},
        {CONF_HOST: HOST, CONF_INTERVAL: 29},
        {CONF_HOST: HOST, CONF_INTERVAL: 86401},
    ],
)
async def test_user_flow_rejects_invalid_input(
    hass: HomeAssistant, inverter: FakeInverter, user_input: dict[str, Any]
) -> None:
    with pytest.raises(InvalidData):
        await _submit_user_step(hass, user_input)
    assert not inverter.requests


@pytest.mark.parametrize("host", ["192.168.1.20", "inverter.local", "2001:db8::1"])
def test_schema_accepts_hostnames_and_ip_literals(host: str) -> None:
    assert CONNECTION_SCHEMA({CONF_HOST: host})[CONF_HOST] == host


@pytest.mark.parametrize("interval", [30, 86400, "45"])
def test_schema_accepts_interval_bounds(interval: int | str) -> None:
    validated = CONNECTION_SCHEMA({CONF_HOST: HOST, CONF_INTERVAL: interval})
    assert validated[CONF_INTERVAL] == int(interval)


def test_schema_requires_a_host() -> None:
    with pytest.raises(probatio.Invalid):
        CONNECTION_SCHEMA({})


async def test_reconfigure_moves_the_entry_to_a_new_address(
    hass: HomeAssistant, inverter: FakeInverter, loaded_entry: MockConfigEntry
) -> None:
    result = await _submit_reconfigure_step(hass, loaded_entry, NEW_ADDRESS)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert loaded_entry.data == {CONF_HOST: "192.0.2.20", CONF_PORT: 8485}
    assert loaded_entry.options == {CONF_INTERVAL: 30}
    assert (loaded_entry.unique_id, loaded_entry.title) == (INVERTER, TITLE)
    assert loaded_entry.state is ConfigEntryState.LOADED
    assert (inverter.requests[-1].host, inverter.requests[-1].port) == ("192.0.2.20", 8485)
    assert loaded_entry.runtime_data.update_interval.total_seconds() == 30


async def test_reconfigure_keeps_the_address_when_only_the_interval_changes(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    result = await _submit_reconfigure_step(
        hass, loaded_entry, {CONF_HOST: HOST, CONF_PORT: PORT, CONF_INTERVAL: 300}
    )

    assert result["reason"] == "reconfigure_successful"
    assert loaded_entry.data == {CONF_HOST: HOST, CONF_PORT: PORT}
    assert loaded_entry.options == {CONF_INTERVAL: 300}


async def test_reconfigure_fails_for_an_address_with_several_inverters(
    hass: HomeAssistant, inverter: FakeInverter, loaded_entry: MockConfigEntry
) -> None:
    inverter.add_inverter("INV2")

    result = await _submit_reconfigure_step(hass, loaded_entry, NEW_ADDRESS)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "multiple_inverters"
    assert loaded_entry.data == {CONF_HOST: HOST, CONF_PORT: PORT}
    assert loaded_entry.options == {CONF_INTERVAL: 60}
    assert loaded_entry.state is ConfigEntryState.LOADED


async def test_reconfigure_refuses_the_address_of_another_inverter(
    hass: HomeAssistant, inverter: FakeInverter, loaded_entry: MockConfigEntry
) -> None:
    inverter.identity = {"inv": [inverter_item("INV2")]}

    result = await _submit_reconfigure_step(hass, loaded_entry, NEW_ADDRESS)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_inverter"
    assert loaded_entry.data == {CONF_HOST: HOST, CONF_PORT: PORT}
    assert loaded_entry.unique_id == INVERTER


@pytest.mark.parametrize(
    ("identity", "error"),
    [(ClientConnectionError(), "cannot_connect"), ({"inv": []}, "no_inverter")],
)
async def test_reconfigure_reports_errors_and_changes_nothing(
    hass: HomeAssistant,
    inverter: FakeInverter,
    loaded_entry: MockConfigEntry,
    identity: Any,
    error: str,
) -> None:
    inverter.identity = identity

    result = await _submit_reconfigure_step(hass, loaded_entry, NEW_ADDRESS)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}
    assert loaded_entry.data == {CONF_HOST: HOST, CONF_PORT: PORT}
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
