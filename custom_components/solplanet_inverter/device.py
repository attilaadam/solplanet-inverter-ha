"""The device of a Solplanet inverter in the device registry."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_MODEL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .const import DOMAIN, MANUFACTURER


def async_register_inverter(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Register the inverter of a config entry as its device, with the model saved at setup."""
    model: str | None = entry.data[CONF_MODEL]
    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, str(entry.unique_id))},
        manufacturer=MANUFACTURER,
        model=model,
        translation_key="inverter_model" if model else "inverter",
        translation_placeholders={"model": model} if model else None,
        serial_number=entry.unique_id,
    )
