"""Constants for the Solplanet integration."""

import logging
from typing import Final

DOMAIN: Final = "solplanet_inverter"
MANUFACTURER: Final = "Solplanet"

LOGGER: Final = logging.getLogger(__package__)

CONF_INTERVAL: Final = "interval"

PROTOCOL_AUTO: Final = "auto"
PROTOCOL_HTTP: Final = "http"
PROTOCOL_HTTPS: Final = "https"

DEFAULT_PORT: Final = 8484
DEFAULT_HTTPS_PORT: Final = 443
DEFAULT_INTERVAL: Final = 60
MIN_INTERVAL: Final = 30
MAX_INTERVAL: Final = 86400
