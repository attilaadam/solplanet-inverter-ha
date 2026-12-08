"""Fixtures of the end-to-end suite: a simulator, Home Assistant and a browser."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from playwright.sync_api import Page, sync_playwright

from .harness import HomeAssistant, Simulator


@pytest.fixture(scope="session")
def simulator(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Simulator]:
    """Return a running inverter simulator that serves no inverter yet."""
    simulator = Simulator(tmp_path_factory.mktemp("simulator"))
    simulator.restart({})
    yield simulator
    simulator.stop()


@pytest.fixture(scope="session")
def home_assistant(tmp_path_factory: pytest.TempPathFactory) -> Iterator[HomeAssistant]:
    """Return a freshly onboarded Home Assistant with the integration mounted."""
    home_assistant = HomeAssistant.start(tmp_path_factory.mktemp("home-assistant"))
    yield home_assistant
    home_assistant.stop()


@pytest.fixture(scope="session")
def page(home_assistant: HomeAssistant) -> Iterator[Page]:
    """Return a browser page that is logged in to the Home Assistant frontend."""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page()
        page.add_init_script(
            f"localStorage.setItem('hassTokens', {home_assistant.frontend_tokens()!r});"
        )
        yield page
        browser.close()
