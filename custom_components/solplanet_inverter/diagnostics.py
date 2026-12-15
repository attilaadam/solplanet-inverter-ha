"""Diagnostics that describe an entry's health without exposing site data."""

from __future__ import annotations

from dataclasses import fields
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.redact import async_redact_data

from .coordinator import SolplanetConfigEntry

TO_REDACT = {CONF_HOST}


def _reported(source: Any) -> dict[str, bool | int] | None:
    """Return which readings a part of a poll reports, and how long its series are."""
    if source is None:
        return None
    return {
        field.name: len(value) if isinstance(value, tuple) else value is not None
        for field in fields(source)
        for value in (getattr(source, field.name),)
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SolplanetConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    diagnostics: dict[str, Any] = {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "options": dict(entry.options),
        "state": entry.state.value,
    }
    if entry.state is not ConfigEntryState.LOADED:
        return diagnostics
    coordinator = entry.runtime_data
    data = coordinator.data
    return {
        **diagnostics,
        "coordinator": {
            "last_update_success": coordinator.last_update_success,
            "inverter": _reported(data.inverter),
            "telemetry": _reported(data.telemetry),
            "dongle": _reported(data.dongle),
            "wlan": _reported(data.wlan),
        },
    }
