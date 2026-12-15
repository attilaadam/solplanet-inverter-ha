"""The device of a Solplanet inverter in the device registry."""

from __future__ import annotations

from typing import Final

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .const import DOMAIN, MANUFACTURER
from .models import InverterInfo

_FIRMWARE_ROLES: Final = (
    ("Master", "master_firmware"),
    ("Slave", "slave_firmware"),
    ("Security", "security_firmware"),
)


def firmware_summary(info: InverterInfo) -> str | None:
    """Return the firmware versions of an inverter, each named by its role."""
    versions = [
        f"{role}: {version}"
        for role, attribute in _FIRMWARE_ROLES
        if (version := getattr(info, attribute))
    ]
    return " / ".join(versions) or None


def async_register_inverter(hass: HomeAssistant, config_entry_id: str, info: InverterInfo) -> None:
    """Register an inverter as the device of a config entry, or update its identity."""
    dr.async_get(hass).async_get_or_create(
        config_entry_id=config_entry_id,
        identifiers={(DOMAIN, info.serial_number)},
        manufacturer=MANUFACTURER,
        model=info.model,
        translation_key="inverter_model" if info.model else "inverter",
        translation_placeholders={"model": info.model} if info.model else None,
        serial_number=info.serial_number,
        sw_version=firmware_summary(info),
    )
