"""Config and options flows of a Solplanet inverter."""

from __future__ import annotations

from typing import Any, Final, override

import probatio
from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_MODEL
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .client import SolplanetClient, SolplanetConnectionError, SolplanetError
from .const import (
    CONF_INTERVAL,
    CONF_INVERTER,
    DEFAULT_INTERVAL,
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
CONNECTION_SCHEMA: Final = probatio.Schema({probatio.Required(CONF_HOST): _HOST}).extend(
    OPTIONS_SCHEMA.schema
)


def _title(inverter: InverterInfo) -> str:
    """Return the title of the entry, which carries no serial number because it is logged."""
    return inverter.model or "Solplanet"


def _entry_data(settings: dict[str, Any], inverter: InverterInfo) -> dict[str, Any]:
    """Return the data of the entry: the address and the model, which never changes."""
    return {CONF_HOST: settings[CONF_HOST], CONF_MODEL: inverter.model}


def _choice(inverter: InverterInfo) -> SelectOptionDict:
    """Return an inverter as an option the user can tell from the others."""
    label = inverter.serial_number
    if inverter.model:
        label = f"{inverter.model} ({inverter.serial_number})"
    return SelectOptionDict(value=inverter.serial_number, label=label)


def _inverter_schema(inverters: list[InverterInfo]) -> probatio.Schema:
    """Return the form that asks which of the inverters to add."""
    return probatio.Schema(
        {
            probatio.Required(CONF_INVERTER): SelectSelector(
                SelectSelectorConfig(
                    options=[_choice(inverter) for inverter in inverters],
                    mode=SelectSelectorMode.LIST,
                )
            )
        }
    )


class SolplanetConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up one inverter, or change where it is reached."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the flow with nothing found yet."""
        self._settings: dict[str, Any] = {}
        self._inverters: dict[str, InverterInfo] = {}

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
            inverters, errors = await self._async_list_inverters(user_input[CONF_HOST])
            if len(inverters) == 1:
                return await self._async_create_entry(user_input, *inverters.values())
            if inverters:
                self._settings, self._inverters = user_input, inverters
                return await self.async_step_inverter()
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(CONNECTION_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_inverter(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask which inverter to add, when the address reports more than one."""
        if user_input is not None:
            inverter = self._inverters[user_input[CONF_INVERTER]]
            return await self._async_create_entry(self._settings, inverter)
        configured = self._async_current_ids()
        choices = [
            inverter
            for serial_number, inverter in self._inverters.items()
            if serial_number not in configured
        ]
        if not choices:
            return self.async_abort(reason="already_configured")
        return self.async_show_form(step_id="inverter", data_schema=_inverter_schema(choices))

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address or polling interval of the configured inverter."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            inverters, errors = await self._async_list_inverters(user_input[CONF_HOST])
            if entry.unique_id in inverters:
                return self.async_update_reload_and_abort(
                    entry,
                    data=_entry_data(user_input, inverters[entry.unique_id]),
                    options={CONF_INTERVAL: user_input[CONF_INTERVAL]},
                )
            if inverters:
                errors = {"base": "wrong_device"}
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                CONNECTION_SCHEMA, user_input or {**entry.data, **entry.options}
            ),
            errors=errors,
        )

    async def _async_create_entry(
        self, settings: dict[str, Any], inverter: InverterInfo
    ) -> ConfigFlowResult:
        """Add the inverter, unless it is already configured."""
        await self.async_set_unique_id(inverter.serial_number)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=_title(inverter),
            data=_entry_data(settings, inverter),
            options={CONF_INTERVAL: settings[CONF_INTERVAL]},
        )

    async def _async_list_inverters(
        self, host: str
    ) -> tuple[dict[str, InverterInfo], dict[str, str]]:
        """Return the inverters reported at the host, or why there are none."""
        try:
            client = SolplanetClient(async_get_clientsession(self.hass), host)
            inverters = await client.get_inverters()
        except SolplanetConnectionError:
            return {}, {"base": "cannot_connect"}
        except SolplanetError:
            return {}, {"base": "invalid_response"}
        except Exception:  # noqa: BLE001 - a flow must report, never crash on, a bug
            LOGGER.exception("Unexpected error while connecting to the inverter")
            return {}, {"base": "unknown"}
        return inverters, {} if inverters else {"base": "no_inverters"}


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
