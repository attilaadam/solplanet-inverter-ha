"""The life of a config entry, from setup to removal, in a real Home Assistant."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError

import pytest
from playwright.sync_api import Page, expect

from .harness import HomeAssistant, Simulator, wait_for

DOMAIN = "solplanet_inverter"
FLOW_API = "/api/config/config_entries/flow"

TELEMETRY = {
    "flg": 1,
    "tim": "20260101120000",
    "tmp": 315,
    "fac": 5000,
    "pac": 2040,
    "sac": 2050,
    "qac": 120,
    "eto": 12560,
    "etd": 243,
    "hto": 1200,
    "pf": 99,
    "wan": 0,
    "err": 0,
    "vac": [2301, 2298, 2304],
    "iac": [27, 26, 28],
    "vpv": [3650, 3720],
    "ipv": [52, 48],
}
SLEEPING_TELEMETRY = {"flg": 255, "pac": 4294967295, "eto": 4294967295, "vac": [], "vpv": []}


def _inverter(serial: str, model: str, data: dict[str, Any]) -> dict[str, Any]:
    """Return how the simulator describes an inverter with its firmware and its telemetry."""
    firmware = {"msw": "SIM-MASTER-1.0 ", "ssw": "SIM-SLAVE-2.0 ", "tsw": "SIM-SECURITY-3.0 "}
    return {"info": {"isn": serial, "model": model, "mty": 12, **firmware}, "data": data}


INVERTER = _inverter("PW-INV-1", "Playwright inverter", TELEMETRY)
SECOND = _inverter("PW-INV-2", "Playwright second", TELEMETRY | {"pac": 2240})
NO_INVERTER: dict[str, Any] = {}
ONE_INVERTER = {"inverters": [INVERTER]}
FAULTY_INVERTER = {
    "inverters": [_inverter("PW-INV-1", "Playwright inverter", TELEMETRY | {"flg": 2, "err": 35})]
}
SLEEPING_SECOND = {
    "inverters": [INVERTER, _inverter("PW-INV-2", "Playwright second", SLEEPING_TELEMETRY)]
}
TWO_INVERTERS = {"inverters": [INVERTER, SECOND]}
ONLY_THE_SECOND = {"inverters": [SECOND]}

TITLE = "Playwright inverter"
EXPECTED_READINGS = {
    "PW-INV-1_ac_power": 2040,
    "PW-INV-1_energy_total": 1256,
    "PW-INV-1_energy_today": 24.3,
}
SECOND_READINGS = {"PW-INV-2_ac_power": 2240}
NO_READING = (None, "unknown", "unavailable")


@dataclass
class Scenario:
    """What earlier tests of this module established for the later ones."""

    entry_id: str = ""
    modified_at: float = 0


@pytest.fixture(scope="module")
def scenario() -> Scenario:
    """Return what the ordered tests of this module hand on to each other."""
    return Scenario()


def _entries(home_assistant: HomeAssistant) -> list[dict[str, Any]]:
    """Return the config entries of the integration."""
    entries: list[dict[str, Any]] = home_assistant.get(
        f"/api/config/config_entries/entry?domain={DOMAIN}"
    )
    return entries


def _loaded_entry(
    home_assistant: HomeAssistant, *, title: str = TITLE, modified_after: float = 0
) -> dict[str, Any] | None:
    """Return the loaded config entry of an inverter, once it was modified."""
    return next(
        (
            entry
            for entry in _entries(home_assistant)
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


def _devices(home_assistant: HomeAssistant, entry_id: str) -> dict[str, dict[str, Any]]:
    """Return every device of the entry by its identifier."""
    return {
        device["identifiers"][0][1]: device
        for device in home_assistant.command("config/device_registry/list")
        if entry_id in device["config_entries"]
    }


def _states(home_assistant: HomeAssistant) -> dict[str, str]:
    """Return the state of every sensor of the entry, by unique ID."""
    return {state["entity_id"]: state["state"] for state in home_assistant.get("/api/states")}


def _state(home_assistant: HomeAssistant, entry_id: str, unique_id: str) -> str | None:
    """Return the state of the sensor with the unique ID, if it exists."""
    return _states(home_assistant).get(_sensors(home_assistant, entry_id).get(unique_id, ""))


def _readings(
    home_assistant: HomeAssistant, entry_id: str, expected: dict[str, float]
) -> dict[str, float] | None:
    """Return the readings of the expected sensors once every one of them reports."""
    sensors, states = _sensors(home_assistant, entry_id), _states(home_assistant)
    values = {unique_id: states.get(sensors.get(unique_id, "")) for unique_id in expected}
    if any(value in NO_READING for value in values.values()):
        return None
    return {unique_id: float(value or 0) for unique_id, value in values.items()}


def _poll(home_assistant: HomeAssistant, entry_id: str) -> None:
    """Make the integration poll the inverter now instead of at its next interval."""
    sensor = next(iter(_sensors(home_assistant, entry_id).values()))
    home_assistant.post("/api/services/homeassistant/update_entity", {"entity_id": sensor})


def _diagnostics(home_assistant: HomeAssistant, entry_id: str) -> dict[str, Any]:
    """Download the diagnostics of the entry."""
    data: dict[str, Any] = home_assistant.get(f"/api/diagnostics/config_entry/{entry_id}")["data"]
    return data


def _registered_diagnostics(home_assistant: HomeAssistant, entry_id: str) -> dict[str, Any] | None:
    """Return the diagnostics once Home Assistant registered them for the integration."""
    try:
        return _diagnostics(home_assistant, entry_id)
    except HTTPError as err:
        if err.code != 404:
            raise
        return None


def _submit_address(
    home_assistant: HomeAssistant, *, entry_id: str | None = None
) -> dict[str, Any]:
    """Submit the address of the simulator to the setup or the reconfigure flow."""
    form = home_assistant.post(
        FLOW_API, {"handler": DOMAIN} | ({"entry_id": entry_id} if entry_id else {})
    )
    assert form["step_id"] == ("reconfigure" if entry_id else "user")
    result: dict[str, Any] = home_assistant.post(
        f"{FLOW_API}/{form['flow_id']}", {"host": "127.0.0.1", "interval": 30}
    )
    return result


def _open_entry_page(page: Page, home_assistant: HomeAssistant, entry_id: str) -> None:
    """Open the page of the integration in the frontend."""
    page.goto(
        f"{home_assistant.base_url}/config/integrations/integration/{DOMAIN}"
        f"?config_entry={entry_id}"
    )
    page.get_by_role("button", name="Configure", exact=True).wait_for()


def _open_entry_menu(page: Page) -> None:
    """Open the menu of the config entry on the integration page."""
    page.get_by_role("button", name="Menu", exact=True).nth(1).click()


def _submit(page: Page) -> None:
    """Press the submit button of the open dialog."""
    page.get_by_role("button", name=re.compile("submit", re.IGNORECASE)).last.click()


def test_frontend_loads(page: Page, home_assistant: HomeAssistant) -> None:
    response = page.goto(home_assistant.base_url, wait_until="domcontentloaded")

    assert response is not None
    assert response.ok
    page.get_by_role("button", name="Confirm", exact=True).click()
    expect(page.get_by_role("button", name="Confirm", exact=True)).to_be_hidden()
    expect(page.get_by_text("Welcome E2E Admin")).to_be_visible(timeout=60_000)


def test_energy_dashboard_is_available(home_assistant: HomeAssistant) -> None:
    assert "energy" in home_assistant.command("get_panels")


def test_address_that_does_not_answer_is_refused(
    home_assistant: HomeAssistant, simulator: Simulator
) -> None:
    simulator.stop()

    result = _submit_address(home_assistant)

    assert result["type"] == "form"
    assert result["errors"] == {"base": "cannot_connect"}
    assert not _entries(home_assistant)


def test_address_that_reports_no_inverter_is_refused(
    home_assistant: HomeAssistant, simulator: Simulator
) -> None:
    simulator.restart(NO_INVERTER)

    result = _submit_address(home_assistant)

    assert result["type"] == "form"
    assert result["errors"] == {"base": "no_inverters"}
    assert not _entries(home_assistant)


def test_only_inverter_at_an_address_is_set_up_without_asking(
    home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    simulator.update(ONE_INVERTER)

    result = _submit_address(home_assistant)

    assert result["type"] == "create_entry"
    assert result["title"] == TITLE
    entry = wait_for(
        lambda: _loaded_entry(home_assistant), timeout=60, what="the config entry to load"
    )
    scenario.entry_id = entry["entry_id"]
    scenario.modified_at = entry["modified_at"]
    readings = wait_for(
        lambda: _readings(home_assistant, scenario.entry_id, EXPECTED_READINGS),
        timeout=60,
        what="the sensors of the inverter to report",
    )
    assert readings == EXPECTED_READINGS
    (device,) = _devices(home_assistant, scenario.entry_id).values()
    assert device["identifiers"] == [[DOMAIN, "PW-INV-1"]]
    assert device["name"] == "Inverter Playwright inverter"
    assert device["serial_number"] == "PW-INV-1"
    assert device["via_device_id"] is None
    assert device["sw_version"] == (
        "Master: SIM-MASTER-1.0 / Slave: SIM-SLAVE-2.0 / Security: SIM-SECURITY-3.0"
    )
    assert _state(home_assistant, scenario.entry_id, "PW-INV-1_status") == "normal"
    assert _state(home_assistant, scenario.entry_id, "PW-INV-1_error") == "no_error"
    assert not any(
        "firmware" in unique_id or "dongle" in unique_id or "wifi" in unique_id
        for unique_id in _sensors(home_assistant, scenario.entry_id)
    )
    diagnostics = wait_for(
        lambda: _registered_diagnostics(home_assistant, scenario.entry_id),
        what="the diagnostics of the integration to be registered",
    )
    assert diagnostics["coordinator"]["last_update_success"]
    assert diagnostics["entry"] == {"host": "**REDACTED**"}
    assert diagnostics["coordinator"]["inverter"]["serial_number"] == "**REDACTED**"
    assert diagnostics["coordinator"]["inverter"]["model"] == "Playwright inverter"
    assert diagnostics["coordinator"]["telemetry"]["error"] == "no_error"


def test_same_inverter_cannot_be_added_twice(
    home_assistant: HomeAssistant, scenario: Scenario
) -> None:
    result = _submit_address(home_assistant)

    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"
    assert [entry["entry_id"] for entry in _entries(home_assistant)] == [scenario.entry_id]


def test_inverter_is_chosen_when_the_address_reports_several(
    home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    simulator.update(SLEEPING_SECOND)

    form = _submit_address(home_assistant)

    assert form["type"] == "form"
    assert form["step_id"] == "inverter"
    (field,) = form["data_schema"]
    assert field["selector"]["select"]["options"] == [
        {"value": "PW-INV-2", "label": "Playwright second (PW-INV-2)"}
    ]
    result = home_assistant.post(f"{FLOW_API}/{form['flow_id']}", {"inverter": "PW-INV-2"})
    assert result["type"] == "create_entry"
    assert result["title"] == "Playwright second"
    second = wait_for(
        lambda: _loaded_entry(home_assistant, title="Playwright second"),
        timeout=60,
        what="the entry of the second inverter to load",
    )["entry_id"]
    assert set(_devices(home_assistant, second)) == {"PW-INV-2"}
    assert set(_devices(home_assistant, scenario.entry_id)) == {"PW-INV-1"}
    assert not _sensors(home_assistant, second)

    simulator.update(TWO_INVERTERS)

    readings = wait_for(
        lambda: _readings(home_assistant, second, SECOND_READINGS),
        timeout=90,
        what="the sensors of the inverter that woke up to report",
    )
    assert readings == SECOND_READINGS
    assert _readings(home_assistant, scenario.entry_id, EXPECTED_READINGS) == EXPECTED_READINGS

    home_assistant.delete(f"/api/config/config_entries/entry/{second}")
    assert [entry["entry_id"] for entry in _entries(home_assistant)] == [scenario.entry_id]


def test_sensors_become_unavailable_while_the_inverter_is_not_reported(
    home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    sensors = _sensors(home_assistant, scenario.entry_id)
    simulator.update(ONLY_THE_SECOND)
    _poll(home_assistant, scenario.entry_id)

    def all_unavailable() -> bool:
        states = _states(home_assistant)
        return all(states.get(sensor) == "unavailable" for sensor in sensors.values())

    wait_for(all_unavailable, timeout=60, what="the sensors to become unavailable")
    assert not _diagnostics(home_assistant, scenario.entry_id)["coordinator"]["last_update_success"]

    simulator.update(ONE_INVERTER)
    _poll(home_assistant, scenario.entry_id)
    readings = wait_for(
        lambda: _readings(home_assistant, scenario.entry_id, EXPECTED_READINGS),
        timeout=60,
        what="the sensors of the inverter to report again",
    )
    assert readings == EXPECTED_READINGS
    assert _sensors(home_assistant, scenario.entry_id) == sensors


def test_sensors_become_unavailable_while_the_inverter_is_unreachable(
    home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    sensors = _sensors(home_assistant, scenario.entry_id)
    simulator.stop()
    _poll(home_assistant, scenario.entry_id)

    def all_unavailable() -> bool:
        states = _states(home_assistant)
        return all(states.get(sensor) == "unavailable" for sensor in sensors.values())

    wait_for(all_unavailable, timeout=60, what="the sensors to become unavailable")

    health = _diagnostics(home_assistant, scenario.entry_id)["coordinator"]
    assert not health["last_update_success"]
    assert _sensors(home_assistant, scenario.entry_id) == sensors

    simulator.restart(ONE_INVERTER)


def test_error_of_the_inverter_is_shown_as_text(
    page: Page, home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    simulator.update(FAULTY_INVERTER)
    _poll(home_assistant, scenario.entry_id)

    wait_for(
        lambda: _state(home_assistant, scenario.entry_id, "PW-INV-1_error") == "grid_lost",
        timeout=60,
        what="the error of the inverter to be reported",
    )
    assert _state(home_assistant, scenario.entry_id, "PW-INV-1_status") == "fault"
    (device,) = _devices(home_assistant, scenario.entry_id).values()
    page.goto(f"{home_assistant.base_url}/config/devices/device/{device['id']}")
    expect(page.get_by_text("Grid lost", exact=True).first).to_be_visible(timeout=30_000)

    simulator.update(ONE_INVERTER)
    _poll(home_assistant, scenario.entry_id)
    wait_for(
        lambda: _state(home_assistant, scenario.entry_id, "PW-INV-1_error") == "no_error",
        timeout=60,
        what="the error of the inverter to clear",
    )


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
        lambda: _loaded_entry(home_assistant, modified_after=scenario.modified_at),
        what="the entry to reload with its new options",
    )
    scenario.modified_at = entry["modified_at"]
    diagnostics = _diagnostics(home_assistant, scenario.entry_id)
    assert diagnostics["options"] == {"interval": 86400}
    assert diagnostics["entry"]["host"] == "**REDACTED**"
    assert _readings(home_assistant, scenario.entry_id, EXPECTED_READINGS) == EXPECTED_READINGS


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


def test_reconfiguration_is_refused_while_the_address_does_not_report_the_inverter(
    page: Page, home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    simulator.update(ONLY_THE_SECOND)

    _reconfigure(page, home_assistant, scenario.entry_id, "30")

    page.get_by_text(
        "Inverters are reported at this address, but not the configured one"
    ).wait_for()
    assert _diagnostics(home_assistant, scenario.entry_id)["options"] == {"interval": 86400}
    assert _loaded_entry(home_assistant) is not None

    simulator.update(NO_INVERTER)
    refused = _submit_address(home_assistant, entry_id=scenario.entry_id)

    assert refused["type"] == "form"
    assert refused["errors"] == {"base": "no_inverters"}


def test_entry_is_reconfigured_in_the_frontend(
    page: Page, home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    simulator.update(ONE_INVERTER)
    sensors = _sensors(home_assistant, scenario.entry_id)

    _reconfigure(page, home_assistant, scenario.entry_id, "30")

    entry = wait_for(
        lambda: _loaded_entry(home_assistant, modified_after=scenario.modified_at),
        what="the entry to reload at its new address",
    )
    scenario.modified_at = entry["modified_at"]
    assert _diagnostics(home_assistant, scenario.entry_id)["options"] == {"interval": 30}
    assert _sensors(home_assistant, scenario.entry_id) == sensors
    assert _readings(home_assistant, scenario.entry_id, EXPECTED_READINGS) == EXPECTED_READINGS


def test_entry_is_deleted_in_the_frontend(
    page: Page, home_assistant: HomeAssistant, scenario: Scenario
) -> None:
    _open_entry_page(page, home_assistant, scenario.entry_id)
    _open_entry_menu(page)
    page.get_by_role("menuitem", name=re.compile("delete|remove", re.IGNORECASE)).click()
    page.get_by_role("button", name=re.compile("delete|remove", re.IGNORECASE)).last.click()

    wait_for(
        lambda: all(entry["entry_id"] != scenario.entry_id for entry in _entries(home_assistant)),
        timeout=20,
        what="the entry to be deleted",
    )
    assert not _sensors(home_assistant, scenario.entry_id)
    assert not _devices(home_assistant, scenario.entry_id)
