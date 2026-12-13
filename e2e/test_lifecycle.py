"""The life of a config entry, from setup to removal, in a real Home Assistant.

The tests share one Home Assistant, one simulator and one config entry, and
each continues where the previous one stopped, so they must run in file order.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.error import HTTPError

import pytest
from playwright.sync_api import Page, expect

from .harness import HomeAssistant, Simulator, wait_for

DOMAIN = "solplanet_inverter"
FLOW_API = "/api/config/config_entries/flow"

INVERTER = {"serial": "PW-INV-1", "model": "Playwright inverter"}
ONE_INVERTER = {"inverters": [INVERTER]}
TWO_INVERTERS = {"inverters": [INVERTER, {"serial": "PW-INV-2", "model": "Second inverter"}]}
TITLE = "Playwright inverter (PW-INV-1)"
EXPECTED_READINGS = {
    "PW-INV-1_ac_power": 2040,
    "PW-INV-1_energy_total": 1256,
    "PW-INV-1_energy_today": 24.3,
}
NO_READING = (None, "unknown", "unavailable")


@dataclass
class Scenario:
    """What earlier tests of this module established for the later ones."""

    entry_id: str = ""
    modified_at: float = 0
    sensors: dict[str, str] = field(default_factory=dict)


@pytest.fixture(scope="module")
def scenario() -> Scenario:
    return Scenario()


def _loaded_entry(
    home_assistant: HomeAssistant, title: str, *, modified_after: float = 0
) -> dict[str, Any] | None:
    """Return the loaded config entry with the title, once it was modified."""
    entries = home_assistant.get(f"/api/config/config_entries/entry?domain={DOMAIN}")
    return next(
        (
            entry
            for entry in entries
            if entry["state"] == "loaded"
            and entry["title"] == title
            and entry["modified_at"] > modified_after
        ),
        None,
    )


def _sensors(home_assistant: HomeAssistant, entry_id: str) -> dict[str, str]:
    """Return the entity ID of every sensor of the entry, by unique ID."""
    return {
        entity["unique_id"]: entity["entity_id"]
        for entity in home_assistant.command("config/entity_registry/list")
        if entity["config_entry_id"] == entry_id
    }


def _states(home_assistant: HomeAssistant) -> dict[str, str]:
    return {state["entity_id"]: state["state"] for state in home_assistant.get("/api/states")}


def _diagnostics(home_assistant: HomeAssistant, entry_id: str) -> dict[str, Any]:
    data: dict[str, Any] = home_assistant.get(f"/api/diagnostics/config_entry/{entry_id}")["data"]
    return data


def _registered_diagnostics(home_assistant: HomeAssistant, entry_id: str) -> dict[str, Any] | None:
    """Return the diagnostics once Home Assistant registered them for the integration.

    That happens in the background after the integration is loaded for the first time.
    """
    try:
        return _diagnostics(home_assistant, entry_id)
    except HTTPError as err:
        if err.code != 404:
            raise
        return None


def _open_entry_page(page: Page, home_assistant: HomeAssistant, entry_id: str) -> None:
    page.goto(
        f"{home_assistant.base_url}/config/integrations/integration/{DOMAIN}"
        f"?config_entry={entry_id}"
    )
    page.get_by_role("button", name="Configure", exact=True).wait_for()


def _open_entry_menu(page: Page) -> None:
    page.get_by_role("button", name="Menu", exact=True).nth(1).click()


def _submit(page: Page) -> None:
    page.get_by_role("button", name=re.compile("submit", re.IGNORECASE)).last.click()


def test_frontend_loads(page: Page, home_assistant: HomeAssistant) -> None:
    response = page.goto(home_assistant.base_url, wait_until="domcontentloaded")

    assert response is not None
    assert response.ok
    page.get_by_role("button", name="Confirm", exact=True).click()
    expect(page.get_by_role("button", name="Confirm", exact=True)).to_be_hidden()
    expect(page.get_by_text("Welcome E2E Admin")).to_be_visible(timeout=60_000)


def _submit_address(home_assistant: HomeAssistant, simulator: Simulator) -> dict[str, Any]:
    """Start the setup flow and submit the address of the simulator."""
    form = home_assistant.post(FLOW_API, {"handler": DOMAIN})
    assert form["step_id"] == "user"
    result: dict[str, Any] = home_assistant.post(
        f"{FLOW_API}/{form['flow_id']}",
        {"host": "127.0.0.1", "port": simulator.port, "interval": 30},
    )
    return result


def _entries(home_assistant: HomeAssistant) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = home_assistant.get(
        f"/api/config/config_entries/entry?domain={DOMAIN}"
    )
    return entries


def _readings(home_assistant: HomeAssistant, scenario: Scenario) -> dict[str, float] | None:
    """Return the expected sensors' readings once every one of them reports."""
    states = _states(home_assistant)
    values = {uid: states.get(scenario.sensors.get(uid, "")) for uid in EXPECTED_READINGS}
    if any(value in NO_READING for value in values.values()):
        return None
    return {uid: float(value or 0) for uid, value in values.items()}


def test_address_without_inverter_is_refused_until_one_answers(
    home_assistant: HomeAssistant, simulator: Simulator
) -> None:
    result = _submit_address(home_assistant, simulator)

    assert result["type"] == "form"
    assert result["errors"] == {"base": "no_inverter"}
    assert not _entries(home_assistant)


def test_address_with_several_inverters_is_refused(
    home_assistant: HomeAssistant, simulator: Simulator
) -> None:
    simulator.restart(TWO_INVERTERS)

    result = _submit_address(home_assistant, simulator)

    assert result["type"] == "abort"
    assert result["reason"] == "multiple_inverters"
    assert not _entries(home_assistant)


def test_inverter_is_set_up_as_a_single_device(
    home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    simulator.restart(ONE_INVERTER)

    result = _submit_address(home_assistant, simulator)

    assert result["type"] == "create_entry"
    assert result["title"] == TITLE
    entry = wait_for(
        lambda: _loaded_entry(home_assistant, TITLE), timeout=60, what="the config entry to load"
    )
    scenario.entry_id = entry["entry_id"]
    scenario.modified_at = entry["modified_at"]
    scenario.sensors = _sensors(home_assistant, scenario.entry_id)

    readings = wait_for(
        lambda: _readings(home_assistant, scenario), what="the sensors of the inverter to report"
    )
    assert readings == EXPECTED_READINGS
    devices = [
        device
        for device in home_assistant.command("config/device_registry/list")
        if scenario.entry_id in device["config_entries"]
    ]
    assert [(device["name"], device["via_device_id"]) for device in devices] == [
        ("Playwright inverter", None)
    ]
    diagnostics = wait_for(
        lambda: _registered_diagnostics(home_assistant, scenario.entry_id),
        what="the diagnostics of the integration to be registered",
    )
    assert diagnostics["coordinator"]["last_update_success"]


def test_same_inverter_cannot_be_added_twice(
    home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    result = _submit_address(home_assistant, simulator)

    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"
    assert [entry["entry_id"] for entry in _entries(home_assistant)] == [scenario.entry_id]


def test_sensors_become_unavailable_while_the_inverter_is_unreachable(
    home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    simulator.stop()

    def all_unavailable() -> bool:
        states = _states(home_assistant)
        return all(states.get(sensor) == "unavailable" for sensor in scenario.sensors.values())

    wait_for(all_unavailable, timeout=45, what="the sensors to become unavailable")

    health = _diagnostics(home_assistant, scenario.entry_id)["coordinator"]
    assert not health["last_update_success"]
    assert _sensors(home_assistant, scenario.entry_id) == scenario.sensors

    simulator.restart(ONE_INVERTER)


def test_polling_interval_is_changed_in_the_options_dialog(
    page: Page, home_assistant: HomeAssistant, scenario: Scenario
) -> None:
    _open_entry_page(page, home_assistant, scenario.entry_id)
    page.get_by_role("button", name="Configure", exact=True).click()
    interval = page.get_by_role("spinbutton")
    expect(interval).to_have_value("30")
    interval.fill("86400")
    _submit(page)

    entry = wait_for(
        lambda: _loaded_entry(home_assistant, TITLE, modified_after=scenario.modified_at),
        what="the entry to reload with its new options",
    )
    scenario.modified_at = entry["modified_at"]
    diagnostics = _diagnostics(home_assistant, scenario.entry_id)
    assert diagnostics["options"] == {"interval": 86400}
    assert diagnostics["entry"]["host"] == "**REDACTED**"
    assert _readings(home_assistant, scenario) == EXPECTED_READINGS


def test_diagnostics_are_downloaded_from_the_entry_menu(
    page: Page, home_assistant: HomeAssistant, scenario: Scenario
) -> None:
    _open_entry_page(page, home_assistant, scenario.entry_id)
    _open_entry_menu(page)

    with page.expect_download() as download:
        page.get_by_role("menuitem", name=re.compile("diagnostic", re.IGNORECASE)).click()

    assert download.value.suggested_filename.endswith(".json")


def _reconfigure(page: Page, home_assistant: HomeAssistant, entry_id: str, interval: str) -> None:
    """Move the entry to ``localhost`` with the interval in the reconfigure dialog."""
    _open_entry_page(page, home_assistant, entry_id)
    _open_entry_menu(page)
    page.get_by_role("menuitem", name=re.compile("reconfigure", re.IGNORECASE)).click()
    page.get_by_text("Reconfigure the Solplanet inverter", exact=True).wait_for()
    page.get_by_role("textbox", name="Host").fill("localhost")
    page.get_by_role("spinbutton", name=re.compile("Polling interval")).fill(interval)
    _submit(page)


def test_reconfiguration_fails_for_an_address_with_several_inverters(
    page: Page, home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    simulator.restart(TWO_INVERTERS)

    _reconfigure(page, home_assistant, scenario.entry_id, "30")

    page.get_by_text("More than one inverter was found at this address.").wait_for()
    assert _diagnostics(home_assistant, scenario.entry_id)["options"] == {"interval": 86400}
    assert _loaded_entry(home_assistant, TITLE) is not None


def test_entry_is_reconfigured_in_the_frontend(
    page: Page, home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    simulator.restart(ONE_INVERTER)

    _reconfigure(page, home_assistant, scenario.entry_id, "30")

    wait_for(
        lambda: _loaded_entry(home_assistant, TITLE, modified_after=scenario.modified_at),
        what="the entry to reload at its new address",
    )
    assert _diagnostics(home_assistant, scenario.entry_id)["options"] == {"interval": 30}
    assert _sensors(home_assistant, scenario.entry_id) == scenario.sensors
    assert _readings(home_assistant, scenario) == EXPECTED_READINGS


def test_entry_is_deleted_in_the_frontend(
    page: Page, home_assistant: HomeAssistant, scenario: Scenario
) -> None:
    _open_entry_page(page, home_assistant, scenario.entry_id)
    _open_entry_menu(page)
    page.get_by_role("menuitem", name=re.compile("delete|remove", re.IGNORECASE)).click()
    page.get_by_role("button", name=re.compile("delete|remove", re.IGNORECASE)).last.click()

    def is_deleted() -> bool:
        entries = home_assistant.get(f"/api/config/config_entries/entry?domain={DOMAIN}")
        return all(entry["entry_id"] != scenario.entry_id for entry in entries)

    wait_for(is_deleted, timeout=20, what="the entry to be deleted")
    assert not _sensors(home_assistant, scenario.entry_id)
