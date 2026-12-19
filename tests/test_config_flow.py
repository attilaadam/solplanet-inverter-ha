"""Tests for the config, reconfigure and options flows."""

from __future__ import annotations

from typing import Any

import probatio
import pytest
from aiohttp import ClientConnectionError
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_MODEL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from pytest_homeassistant.common import MockConfigEntry

from custom_components.solplanet_inverter.config_flow import CONNECTION_SCHEMA
from custom_components.solplanet_inverter.const import CONF_INTERVAL, CONF_INVERTER, DOMAIN

from .common import HOST, INVERTER, MODEL, ORIGIN, TITLE, FakeLocalApi, inverter_item
from .conftest import ENTRY_DATA

USER_INPUT = {CONF_HOST: HOST, CONF_INTERVAL: 120}
NEW_HOST = "192.0.2.20"
NEW_ADDRESS = {CONF_HOST: NEW_HOST, CONF_INTERVAL: 30}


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


def _choices(result: ConfigFlowResult) -> dict[str, str]:
    """Return the label of every inverter the selection form offers, by serial number."""
    assert result["data_schema"] is not None
    (selector,) = result["data_schema"].schema.values()
    return {option["value"]: option["label"] for option in selector.config["options"]}


async def test_user_flow_adds_the_only_inverter_at_the_address_without_asking(
    hass: HomeAssistant, api: FakeLocalApi
) -> None:
    result = await _submit_user_step(hass, USER_INPUT)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == TITLE
    assert result["data"] == ENTRY_DATA
    assert result["options"] == {CONF_INTERVAL: 120}
    assert result["result"].unique_id == INVERTER
    assert str(api.requests[0]) == f"{ORIGIN}/getdev.cgi?device=2"


async def test_user_flow_titles_an_inverter_without_model(
    hass: HomeAssistant, api: FakeLocalApi
) -> None:
    api.inverters = {"inv": [{"isn": INVERTER}]}

    result = await _submit_user_step(hass, USER_INPUT)

    assert result["title"] == "Solplanet"


async def test_user_flow_applies_defaults_and_strips_the_host(
    hass: HomeAssistant, api: FakeLocalApi
) -> None:
    result = await _submit_user_step(hass, {CONF_HOST: f" {HOST} "})

    assert result["data"] == ENTRY_DATA
    assert result["options"] == {CONF_INTERVAL: 60}


async def test_user_flow_asks_which_inverter_to_add_when_the_address_reports_several(
    hass: HomeAssistant, api: FakeLocalApi
) -> None:
    api.add_inverter("INV2", "ASW8000")
    api.add_inverter("INV3", None)

    result = await _submit_user_step(hass, USER_INPUT)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "inverter"
    assert _choices(result) == {
        INVERTER: f"{TITLE} ({INVERTER})",
        "INV2": "ASW8000 (INV2)",
        "INV3": "INV3",
    }

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_INVERTER: "INV2"}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "ASW8000"
    assert result["data"] == {CONF_HOST: HOST, CONF_MODEL: "ASW8000"}
    assert result["options"] == {CONF_INTERVAL: 120}
    assert result["result"].unique_id == "INV2"


async def test_user_flow_only_offers_inverters_that_are_not_configured(
    hass: HomeAssistant, api: FakeLocalApi, config_entry: MockConfigEntry
) -> None:
    api.add_inverter("INV2")
    api.add_inverter("INV3")

    result = await _submit_user_step(hass, USER_INPUT)

    assert set(_choices(result)) == {"INV2", "INV3"}
    with pytest.raises(InvalidData):
        await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_INVERTER: INVERTER})


async def test_user_flow_aborts_when_every_listed_inverter_is_configured(
    hass: HomeAssistant, api: FakeLocalApi, config_entry: MockConfigEntry
) -> None:
    api.add_inverter("INV2")
    MockConfigEntry(domain=DOMAIN, unique_id="INV2", data=ENTRY_DATA).add_to_hass(hass)

    result = await _submit_user_step(hass, USER_INPUT)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_user_flow_aborts_for_a_configured_inverter_at_any_address(
    hass: HomeAssistant, api: FakeLocalApi, config_entry: MockConfigEntry
) -> None:
    result = await _submit_user_step(hass, NEW_ADDRESS)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert config_entry.data == ENTRY_DATA


@pytest.mark.parametrize(
    ("inverters", "error"),
    [
        (ClientConnectionError(), "cannot_connect"),
        (TimeoutError(), "cannot_connect"),
        (None, "invalid_response"),
        ({"unexpected": "payload"}, "invalid_response"),
        ("not json", "invalid_response"),
        ({"inv": []}, "no_inverters"),
        ({"inv": [{"model": "no serial"}]}, "no_inverters"),
        (RuntimeError("bug"), "unknown"),
    ],
)
async def test_user_flow_reports_errors_and_recovers(
    hass: HomeAssistant, api: FakeLocalApi, inverters: Any, error: str
) -> None:
    api.inverters = inverters
    result = await _submit_user_step(hass, USER_INPUT)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": error}

    api.inverters = {"inv": [inverter_item()]}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_adding_an_inverter_only_asks_for_the_inverter_list_and_its_telemetry(
    hass: HomeAssistant, api: FakeLocalApi
) -> None:
    result = await _submit_user_step(hass, USER_INPUT)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert set(api.paths()) == {
        "/getdev.cgi?device=2",
        f"/getdevdata.cgi?device=2&sn={INVERTER}",
    }


@pytest.mark.parametrize(
    "user_input",
    [
        {CONF_HOST: ""},
        {CONF_HOST: "http://api"},
        {CONF_HOST: "api/path"},
        {CONF_HOST: "user@api"},
        {CONF_HOST: "x" * 254},
        {CONF_HOST: HOST, "port": 8484},
        {CONF_HOST: HOST, "protocol": "https"},
        {CONF_HOST: HOST, "verify_ssl": True},
        {CONF_HOST: HOST, CONF_INTERVAL: 9},
        {CONF_HOST: HOST, CONF_INTERVAL: 86401},
    ],
)
async def test_user_flow_rejects_invalid_input(
    hass: HomeAssistant, api: FakeLocalApi, user_input: dict[str, Any]
) -> None:
    with pytest.raises(InvalidData):
        await _submit_user_step(hass, user_input)
    assert not api.requests


@pytest.mark.parametrize("host", ["192.168.1.20", "api.local", "2001:db8::1"])
def test_schema_accepts_hostnames_and_ip_literals(host: str) -> None:
    assert CONNECTION_SCHEMA({CONF_HOST: host})[CONF_HOST] == host


@pytest.mark.parametrize("interval", [10, 86400, "45"])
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
    assert suggested == {CONF_HOST: HOST, CONF_INTERVAL: 60}


async def test_reconfigure_moves_the_entry_to_a_new_address(
    hass: HomeAssistant, api: FakeLocalApi, loaded_entry: MockConfigEntry
) -> None:
    result = await _submit_reconfigure_step(hass, loaded_entry, NEW_ADDRESS)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert loaded_entry.data == {CONF_HOST: NEW_HOST, CONF_MODEL: MODEL}
    assert loaded_entry.options == {CONF_INTERVAL: 30}
    assert (loaded_entry.unique_id, loaded_entry.title) == (INVERTER, TITLE)
    assert loaded_entry.state is ConfigEntryState.LOADED
    assert str(api.requests[-1].origin()) == f"http://{NEW_HOST}:8484"
    assert loaded_entry.runtime_data.update_interval.total_seconds() == 30


async def test_reconfigure_keeps_the_address_when_only_the_interval_changes(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    result = await _submit_reconfigure_step(
        hass, loaded_entry, {CONF_HOST: HOST, CONF_INTERVAL: 300}
    )

    assert result["reason"] == "reconfigure_successful"
    assert loaded_entry.data == ENTRY_DATA
    assert loaded_entry.options == {CONF_INTERVAL: 300}


async def test_reconfigure_finds_the_inverter_among_several_without_asking(
    hass: HomeAssistant, api: FakeLocalApi, loaded_entry: MockConfigEntry
) -> None:
    api.inverters = {"inv": [inverter_item("INV2"), inverter_item()]}
    api.inverter_data["INV2"] = {"pac": 1}

    result = await _submit_reconfigure_step(hass, loaded_entry, NEW_ADDRESS)

    assert result["reason"] == "reconfigure_successful"
    assert loaded_entry.unique_id == INVERTER


@pytest.mark.parametrize(
    ("inverters", "error"),
    [
        (ClientConnectionError(), "cannot_connect"),
        ({"no": "list"}, "invalid_response"),
        ({"inv": []}, "no_inverters"),
        ({"inv": [inverter_item("INV2")]}, "wrong_device"),
        ({"inv": [inverter_item("INV2"), inverter_item("INV3")]}, "wrong_device"),
    ],
)
async def test_reconfigure_reports_errors_and_changes_nothing(
    hass: HomeAssistant,
    api: FakeLocalApi,
    loaded_entry: MockConfigEntry,
    inverters: Any,
    error: str,
) -> None:
    api.inverters = inverters

    result = await _submit_reconfigure_step(hass, loaded_entry, NEW_ADDRESS)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    assert result["errors"] == {"base": error}
    assert loaded_entry.data == ENTRY_DATA
    assert loaded_entry.options == {CONF_INTERVAL: 60}
    assert loaded_entry.unique_id == INVERTER

    api.inverters = {"inv": [inverter_item()]}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], NEW_ADDRESS)
    assert result["reason"] == "reconfigure_successful"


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
