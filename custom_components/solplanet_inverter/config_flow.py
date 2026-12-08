"""Config and options flows of the Solplanet inverter."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final, override

import probatio
from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.data_entry_flow import AbortFlow
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import (
    SolplanetClient,
    SolplanetConnectionError,
    SolplanetError,
    SolplanetMultipleInvertersError,
    SolplanetNoInverterError,
)
from .const import (
    CONF_INTERVAL,
    DEFAULT_INTERVAL,
    DEFAULT_PORT,
    DOMAIN,
    LOGGER,
    MAX_INTERVAL,
    MIN_INTERVAL,
)
from .coordinator import SolplanetConfigEntry
from .models import InverterInfo

_HOST: Final = probatio.All(
    probatio.Strip,
    probatio.NonEmpty(),
    probatio.Length(max=253),
    probatio.Match(r"^[A-Za-z0-9._:-]+$"),
)
_INTERVAL: Final = probatio.All(
    probatio.Coerce(int), probatio.Range(min=MIN_INTERVAL, max=MAX_INTERVAL)
)

OPTIONS_SCHEMA: Final = probatio.Schema(
    {probatio.Required(CONF_INTERVAL, default=DEFAULT_INTERVAL): _INTERVAL}
)
CONNECTION_SCHEMA: Final = probatio.Schema(
    {
        probatio.Required(CONF_HOST): _HOST,
        probatio.Required(CONF_PORT, default=DEFAULT_PORT): probatio.All(
            probatio.Coerce(int), probatio.Range(min=1, max=65535)
        ),
    }
).extend(OPTIONS_SCHEMA.schema)


def _title(inverter: InverterInfo) -> str:
    return f"{inverter.model or 'Solplanet'} ({inverter.serial_number})"


def _split(user_input: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Split a submitted form into the entry's connection data and its options."""
    data = {CONF_HOST: user_input[CONF_HOST], CONF_PORT: user_input[CONF_PORT]}
    return data, {CONF_INTERVAL: user_input[CONF_INTERVAL]}


class SolplanetConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up or reconfigure the connection to an inverter."""

    VERSION = 1

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: SolplanetConfigEntry) -> SolplanetOptionsFlow:
        """Return the options flow."""
        return SolplanetOptionsFlow()

    @override
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the address of an inverter and add it."""
        errors: dict[str, str] = {}
        if user_input is not None:
            inverter, errors = await self._async_identify(user_input)
            if inverter is not None:
                await self.async_set_unique_id(inverter.serial_number)
                self._abort_if_unique_id_configured()
                data, options = _split(user_input)
                return self.async_create_entry(title=_title(inverter), data=data, options=options)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(CONNECTION_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address or polling interval of the configured inverter."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            inverter, errors = await self._async_identify(user_input)
            if inverter is not None:
                await self.async_set_unique_id(inverter.serial_number)
                self._abort_if_unique_id_mismatch(reason="wrong_inverter")
                data, options = _split(user_input)
                return self.async_update_reload_and_abort(entry, data=data, options=options)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                CONNECTION_SCHEMA, user_input or {**entry.data, **entry.options}
            ),
            errors=errors,
        )

    async def _async_identify(
        self, user_input: Mapping[str, Any]
    ) -> tuple[InverterInfo | None, dict[str, str]]:
        """Return the inverter at the address, or the form errors of the attempt.

        An address that reports more than one inverter is not supported: the
        flow is aborted, and nothing is created or changed.
        """
        try:
            client = SolplanetClient(
                async_get_clientsession(self.hass), user_input[CONF_HOST], user_input[CONF_PORT]
            )
            return await client.get_inverter(), {}
        except SolplanetMultipleInvertersError as err:
            raise AbortFlow("multiple_inverters") from err
        except SolplanetNoInverterError:
            return None, {"base": "no_inverter"}
        except SolplanetConnectionError:
            return None, {"base": "cannot_connect"}
        except SolplanetError:
            return None, {"base": "invalid_response"}
        except Exception:  # noqa: BLE001 - a flow must report, never crash on, a bug
            LOGGER.exception("Unexpected error while connecting to the inverter")
            return None, {"base": "unknown"}


class SolplanetOptionsFlow(OptionsFlowWithReload):
    """Change the polling interval; the entry reloads to apply it."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the polling interval."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, self.config_entry.options
            ),
        )
