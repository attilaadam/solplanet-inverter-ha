"""Config and options flows of a Solplanet Wi-Fi stick."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final, override

import probatio
from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_PROTOCOL, CONF_VERIFY_SSL
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .client import SolplanetConnectionError, SolplanetError
from .connection import Connection
from .const import (
    CONF_INTERVAL,
    DEFAULT_HTTPS_PORT,
    DEFAULT_INTERVAL,
    DEFAULT_PORT,
    DOMAIN,
    LOGGER,
    MAX_INTERVAL,
    MIN_INTERVAL,
    PROTOCOL_AUTO,
    PROTOCOL_HTTP,
    PROTOCOL_HTTPS,
)
from .coordinator import SolplanetConfigEntry
from .models import DongleInfo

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
        probatio.Required(CONF_PROTOCOL, default=PROTOCOL_AUTO): SelectSelector(
            SelectSelectorConfig(
                options=[PROTOCOL_AUTO, PROTOCOL_HTTP, PROTOCOL_HTTPS],
                mode=SelectSelectorMode.DROPDOWN,
                translation_key="protocol",
            )
        ),
        probatio.Optional(CONF_PORT): probatio.All(
            probatio.Coerce(int), probatio.Range(min=1, max=65535)
        ),
        probatio.Required(CONF_VERIFY_SSL, default=False): BooleanSelector(),
    }
).extend(OPTIONS_SCHEMA.schema)


def _title(dongle: DongleInfo) -> str:
    """Return the title of the entry, which carries no serial number because it is logged."""
    return dongle.name or "Solplanet"


def _connections(user_input: Mapping[str, Any]) -> list[Connection]:
    """Return the connections to try for a submitted form, in order."""
    port = user_input.get(CONF_PORT)
    protocol = user_input[CONF_PROTOCOL]
    return [
        Connection(
            host=user_input[CONF_HOST],
            port=port or default_port,
            use_https=use_https,
            verify_certificate=use_https and user_input[CONF_VERIFY_SSL],
        )
        for candidate, use_https, default_port in (
            (PROTOCOL_HTTP, False, DEFAULT_PORT),
            (PROTOCOL_HTTPS, True, DEFAULT_HTTPS_PORT),
        )
        if protocol in (PROTOCOL_AUTO, candidate)
    ]


def _form_values(entry: SolplanetConfigEntry) -> dict[str, Any]:
    """Return the settings of an entry as the connection form shows them."""
    connection = Connection.from_entry_data(entry.data)
    return {
        CONF_HOST: connection.host,
        CONF_PROTOCOL: PROTOCOL_HTTPS if connection.use_https else PROTOCOL_HTTP,
        CONF_PORT: connection.port,
        CONF_VERIFY_SSL: connection.verify_certificate,
        **entry.options,
    }


class SolplanetConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up or reconfigure the connection to a Wi-Fi stick."""

    VERSION = 1

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: SolplanetConfigEntry) -> SolplanetOptionsFlow:
        """Return the options flow."""
        return SolplanetOptionsFlow()

    @override
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the address of a Wi-Fi stick and add it."""
        errors: dict[str, str] = {}
        if user_input is not None:
            dongle, data, errors = await self._async_identify(user_input)
            if dongle is not None:
                await self.async_set_unique_id(dongle.serial_number)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=_title(dongle),
                    data=data,
                    options={CONF_INTERVAL: user_input[CONF_INTERVAL]},
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(CONNECTION_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address or polling interval of the configured Wi-Fi stick."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            dongle, data, errors = await self._async_identify(user_input)
            if dongle is not None:
                await self.async_set_unique_id(dongle.serial_number)
                self._abort_if_unique_id_mismatch(reason="wrong_device")
                return self.async_update_reload_and_abort(
                    entry, data=data, options={CONF_INTERVAL: user_input[CONF_INTERVAL]}
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                CONNECTION_SCHEMA, user_input or _form_values(entry)
            ),
            errors=errors,
        )

    async def _async_identify(
        self, user_input: Mapping[str, Any]
    ) -> tuple[DongleInfo | None, dict[str, Any], dict[str, str]]:
        """Return the stick at the address with the connection settings that reach it."""
        error = "cannot_connect"
        for connection in _connections(user_input):
            try:
                dongle = await connection.create_client(self.hass).get_dongle()
            except SolplanetConnectionError:
                continue
            except SolplanetError:
                error = "invalid_response"
            except Exception:  # noqa: BLE001 - a flow must report, never crash on, a bug
                LOGGER.exception("Unexpected error while connecting to the Wi-Fi stick")
                return None, {}, {"base": "unknown"}
            else:
                return dongle, connection.as_entry_data(), {}
        return None, {}, {"base": error}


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
