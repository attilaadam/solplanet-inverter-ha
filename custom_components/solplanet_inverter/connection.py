"""Connection settings of a Solplanet Wi-Fi stick, as a config entry stores them."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Self

from homeassistant.const import CONF_HOST, CONF_PORT, CONF_SSL, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import SolplanetClient


@dataclass(frozen=True, slots=True, kw_only=True)
class Connection:
    """The address of a Wi-Fi stick and how it is reached."""

    host: str
    port: int
    use_https: bool = False
    verify_certificate: bool = False

    @classmethod
    def from_entry_data(cls, data: Mapping[str, Any]) -> Self:
        """Build the connection from the data of a config entry."""
        use_https = data.get(CONF_SSL, False)
        return cls(
            host=data[CONF_HOST],
            port=data[CONF_PORT],
            use_https=use_https,
            verify_certificate=use_https and data.get(CONF_VERIFY_SSL, False),
        )

    def as_entry_data(self) -> dict[str, Any]:
        """Return the connection as the data of a config entry."""
        return {
            CONF_HOST: self.host,
            CONF_PORT: self.port,
            CONF_SSL: self.use_https,
            CONF_VERIFY_SSL: self.verify_certificate,
        }

    def create_client(self, hass: HomeAssistant) -> SolplanetClient:
        """Return a client that reaches the stick over this connection."""
        session = async_get_clientsession(
            hass, verify_ssl=self.verify_certificate or not self.use_https
        )
        return SolplanetClient(session, self.host, self.port, use_https=self.use_https)
