"""Constants for the Solplanet integration."""

import logging
from typing import Final

DOMAIN: Final = "solplanet_inverter"
MANUFACTURER: Final = "Solplanet"

LOGGER: Final = logging.getLogger(__package__)

CONF_INTERVAL: Final = "interval"
CONF_INVERTER: Final = "inverter"

DEFAULT_INTERVAL: Final = 60
MIN_INTERVAL: Final = 10
MAX_INTERVAL: Final = 86400
