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

STICK = "PW-STICK-1"
DONGLE = {"serial": STICK}
INVERTER = {"serial": "PW-INV-1", "model": "Playwright inverter"}
HYBRID = {"serial": "PW-INV-2", "model": "Playwright hybrid", "battery": True}
NO_DEVICES = {"dongle": DONGLE}
ONE_INVERTER = {"dongle": DONGLE, "inverters": [INVERTER]}
SLEEPING_HYBRID = {
    "dongle": DONGLE,
    "inverters": [INVERTER, HYBRID | {"sleeping": True}],
    "meter": True,
}
EVERYTHING = {"dongle": DONGLE, "inverters": [INVERTER, HYBRID], "meter": True}
ANOTHER_STICK = {"dongle": {"serial": "PW-STICK-2"}, "inverters": [INVERTER]}

TITLE = "Wi-Fi Stick"
EXPECTED_READINGS = {
    "PW-INV-1_ac_power": 2040,
    "PW-INV-1_energy_total": 1256,
    "PW-INV-1_energy_today": 24.3,
}
HYBRID_READINGS = {
    "PW-INV-2_ac_power": 2240,
    "PW-INV-2_battery_state_of_charge": 64,
    f"{STICK}_meter_energy_import_total": 452,
}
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
    home_assistant: HomeAssistant, *, modified_after: float = 0
) -> dict[str, Any] | None:
    """Return the loaded config entry of the stick, once it was modified."""
    return next(
        (
            entry
            for entry in _entries(home_assistant)
            if entry["state"] == "loaded"
            and entry["title"] == TITLE
            and entry["modified_at"] > modified_after
        ),
        None,
    )


def _delete_device(home_assistant: HomeAssistant, device_id: str) -> bool:
    """Delete a device, and tell whether Home Assistant allowed it."""
    try:
        home_assistant.command("config/device_registry/remove", device_id=device_id)
    except AssertionError:
        return False
    return True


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
    """Make the integration poll the stick now instead of at its next interval."""
    sensor = _sensors(home_assistant, entry_id)[f"{STICK}_protocol_version"]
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
    home_assistant: HomeAssistant,
    simulator: Simulator,
    *,
    entry_id: str | None = None,
    **settings: Any,
) -> dict[str, Any]:
    """Submit the address of the simulator to the setup or the reconfigure flow."""
    form = home_assistant.post(
        FLOW_API, {"handler": DOMAIN} | ({"entry_id": entry_id} if entry_id else {})
    )
    assert form["step_id"] == ("reconfigure" if entry_id else "user")
    result: dict[str, Any] = home_assistant.post(
        f"{FLOW_API}/{form['flow_id']}",
        {"host": "127.0.0.1", "port": simulator.port, "interval": 30} | settings,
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

    result = _submit_address(home_assistant, simulator)

    assert result["type"] == "form"
    assert result["errors"] == {"base": "cannot_connect"}
    assert not _entries(home_assistant)


def test_stick_is_set_up_before_it_lists_an_inverter(
    home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    simulator.restart(NO_DEVICES)

    result = _submit_address(home_assistant, simulator)

    assert result["type"] == "create_entry"
    assert result["title"] == TITLE
    entry = wait_for(
        lambda: _loaded_entry(home_assistant), timeout=60, what="the config entry to load"
    )
    scenario.entry_id = entry["entry_id"]
    scenario.modified_at = entry["modified_at"]
    devices = _devices(home_assistant, scenario.entry_id)
    assert {identifier: device["name"] for identifier, device in devices.items()} == {
        STICK: "Solplanet Wi-Fi stick"
    }
    assert _state(home_assistant, scenario.entry_id, f"{STICK}_ssid") == "Simulated network"
    assert _state(home_assistant, scenario.entry_id, f"{STICK}_signal_strength") == "-62"
    diagnostics = wait_for(
        lambda: _registered_diagnostics(home_assistant, scenario.entry_id),
        what="the diagnostics of the integration to be registered",
    )
    assert diagnostics["coordinator"]["last_update_success"]
    assert diagnostics["entry"] == {
        "host": "**REDACTED**",
        "port": simulator.port,
        "ssl": False,
        "verify_ssl": False,
    }


def test_same_stick_cannot_be_added_twice(
    home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    result = _submit_address(home_assistant, simulator)

    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"
    assert [entry["entry_id"] for entry in _entries(home_assistant)] == [scenario.entry_id]


def test_inverter_that_appears_is_added_without_a_reload(
    home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    simulator.update(ONE_INVERTER)
    _poll(home_assistant, scenario.entry_id)

    readings = wait_for(
        lambda: _readings(home_assistant, scenario.entry_id, EXPECTED_READINGS),
        timeout=60,
        what="the sensors of the new inverter to report",
    )

    assert readings == EXPECTED_READINGS
    devices = _devices(home_assistant, scenario.entry_id)
    assert set(devices) == {STICK, "PW-INV-1"}
    assert devices["PW-INV-1"]["via_device_id"] == devices[STICK]["id"]
    assert devices["PW-INV-1"]["sw_version"] == "SIM-MASTER-1.0 / SIM-SLAVE-2.0 / SIM-SECURITY-3.0"
    sensors = _sensors(home_assistant, scenario.entry_id)
    assert not any("battery" in unique_id or "meter" in unique_id for unique_id in sensors)


def test_sleeping_inverter_gets_its_sensors_when_it_wakes_up(
    home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    simulator.update(SLEEPING_HYBRID)
    _poll(home_assistant, scenario.entry_id)

    wait_for(
        lambda: _state(home_assistant, scenario.entry_id, "PW-INV-2_master_firmware"),
        timeout=60,
        what="the sleeping inverter to be added",
    )
    assert "PW-INV-2_ac_power" not in _sensors(home_assistant, scenario.entry_id)

    simulator.update(EVERYTHING)
    _poll(home_assistant, scenario.entry_id)

    readings = wait_for(
        lambda: _readings(home_assistant, scenario.entry_id, HYBRID_READINGS),
        timeout=60,
        what="the sensors of the inverter that woke up to report",
    )
    assert readings == HYBRID_READINGS


def test_battery_and_meter_are_devices_of_their_own(
    home_assistant: HomeAssistant, scenario: Scenario
) -> None:
    devices = _devices(home_assistant, scenario.entry_id)

    assert {identifier: device["name"] for identifier, device in devices.items()} == {
        STICK: "Solplanet Wi-Fi stick",
        "PW-INV-1": "Inverter Playwright inverter",
        "PW-INV-2": "Inverter Playwright hybrid",
        "PW-INV-2_battery": "Battery",
        f"{STICK}_meter": "Energy meter",
    }
    assert devices["PW-INV-2_battery"]["via_device_id"] == devices["PW-INV-2"]["id"]
    assert devices[f"{STICK}_meter"]["via_device_id"] == devices[STICK]["id"]
    assert _state(home_assistant, scenario.entry_id, "PW-INV-2_battery_work_mode") == (
        "self_consumption"
    )


def test_device_that_is_gone_can_be_deleted(
    home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    devices = _devices(home_assistant, scenario.entry_id)
    with pytest.raises(AssertionError, match="'success': False"):
        home_assistant.command("config/device_registry/remove", device_id=devices["PW-INV-2"]["id"])

    simulator.update(ONE_INVERTER)
    _poll(home_assistant, scenario.entry_id)
    wait_for(
        lambda: (
            _state(home_assistant, scenario.entry_id, "PW-INV-2_ac_power") == "unavailable"
            and _state(home_assistant, scenario.entry_id, f"{STICK}_meter_power") == "0"
        ),
        timeout=60,
        what="the sensors of the removed inverter to become unavailable",
    )
    assert _readings(home_assistant, scenario.entry_id, EXPECTED_READINGS) == EXPECTED_READINGS

    for identifier in ("PW-INV-2_battery", "PW-INV-2", f"{STICK}_meter"):
        wait_for(
            lambda device_id=devices[identifier]["id"]: _delete_device(home_assistant, device_id),
            timeout=60,
            what=f"the device {identifier} to be deleted",
        )

    wait_for(
        lambda: (
            _loaded_entry(home_assistant) is not None
            and _readings(home_assistant, scenario.entry_id, EXPECTED_READINGS)
        ),
        timeout=60,
        what="the entry to reload without the deleted devices",
    )
    assert set(_devices(home_assistant, scenario.entry_id)) == {STICK, "PW-INV-1"}
    sensors = _sensors(home_assistant, scenario.entry_id)
    assert not any(unique_id.startswith(("PW-INV-2", f"{STICK}_meter")) for unique_id in sensors)


def test_sensors_become_unavailable_while_the_stick_is_unreachable(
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
    page.get_by_text("Reconfigure the Solplanet Wi-Fi stick", exact=True).wait_for()
    page.get_by_role("textbox", name="Host").fill("localhost")
    page.get_by_role("spinbutton", name=re.compile("Polling interval")).fill(interval)
    _submit(page)


def test_reconfiguration_is_refused_for_another_stick(
    page: Page, home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    simulator.update(ANOTHER_STICK)

    _reconfigure(page, home_assistant, scenario.entry_id, "30")

    page.get_by_text("A different Wi-Fi stick was found at this address.").wait_for()
    assert _diagnostics(home_assistant, scenario.entry_id)["options"] == {"interval": 86400}
    assert _loaded_entry(home_assistant) is not None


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


def test_stick_that_switched_to_https_is_found_by_reconfiguring(
    home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    simulator.restart(ONE_INVERTER, https=True)

    refused = _submit_address(
        home_assistant, simulator, entry_id=scenario.entry_id, protocol="http"
    )
    assert refused["type"] == "form"
    assert refused["errors"] == {"base": "cannot_connect"}

    result: dict[str, Any] = home_assistant.post(
        f"{FLOW_API}/{refused['flow_id']}",
        {"host": "127.0.0.1", "port": simulator.port, "protocol": "auto", "interval": 30},
    )

    assert result["type"] == "abort"
    assert result["reason"] == "reconfigure_successful"
    wait_for(
        lambda: _loaded_entry(home_assistant, modified_after=scenario.modified_at),
        what="the entry to reload over HTTPS",
    )
    assert _diagnostics(home_assistant, scenario.entry_id)["entry"] == {
        "host": "**REDACTED**",
        "port": simulator.port,
        "ssl": True,
        "verify_ssl": False,
    }
    readings = wait_for(
        lambda: _readings(home_assistant, scenario.entry_id, EXPECTED_READINGS),
        what="the inverter to report over HTTPS",
    )
    assert readings == EXPECTED_READINGS


def test_certificate_of_the_stick_is_only_verified_on_request(
    home_assistant: HomeAssistant, simulator: Simulator, scenario: Scenario
) -> None:
    result = _submit_address(
        home_assistant, simulator, entry_id=scenario.entry_id, protocol="https", verify_ssl=True
    )

    assert result["type"] == "form"
    assert result["errors"] == {"base": "cannot_connect"}
    assert not _diagnostics(home_assistant, scenario.entry_id)["entry"]["verify_ssl"]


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
