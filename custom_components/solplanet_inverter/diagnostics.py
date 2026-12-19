"""Diagnostics that show the values of an entry's last poll, with its identifiers redacted."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.redact import async_redact_data

from .coordinator import SolplanetConfigEntry

TO_REDACT = {CONF_HOST, "serial_number"}


def _values(source: Any) -> dict[str, Any] | None:
    """Return the values of a part of a poll, with the identifiers redacted."""
    return None if source is None else async_redact_data(asdict(source), TO_REDACT)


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
            "inverter": _values(data.inverter),
            "telemetry": _values(data.telemetry),
        },
    }
