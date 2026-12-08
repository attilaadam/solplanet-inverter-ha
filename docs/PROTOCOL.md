# Local Solplanet protocol notes

Everything below describes what the integration assumes about the local JSON API of a Solplanet inverter. These are **provisional observations, not a specification**: they come from a limited set of devices and must be confirmed against sanitized captures before they are changed or extended. All of it is implemented in one place, [`models.py`](../custom_components/solplanet_inverter/models.py), and requested by [`client.py`](../custom_components/solplanet_inverter/client.py).

## The API

The API is served over plain, unauthenticated HTTP, by default on port 8484. Every request is a `GET` and answers with a JSON object.

The integration uses two requests:

| | Request | Returns |
| --- | --- | --- |
| Identity | `/getdev.cgi?device=2` | Who the inverter is |
| Telemetry | `/getdevdata.cgi?device=2&sn=<inverter serial>` | What the inverter measures |

### Readings

A reading is a JSON number that is divided by the divisor given below to obtain the unit. It counts as not reported when it is absent, not a finite number, or one of `0xFFFFFFFF`, `0x80000000`, `0xFFFF`, `0x8000` or `-32768`.

## Identity

The response lists inverters in the array `inv`. Each item has:

| Field | Meaning | Model attribute |
| --- | --- | --- |
| `isn` | Serial number | `serial_number` |
| `model` | Model | `model` |
| `msw` | Software version | `software_version` |

Seen but not used: `mty`, `ssw`, `tsw`.

An item without `isn` is ignored, and items repeating a serial number count once. The integration supports **exactly one inverter per address**:

| `inv` lists | Setup and reconfiguration | A configured entry |
| --- | --- | --- |
| No inverter | Refused; the form can be submitted again | Setup is retried |
| One inverter | Accepted | Loads, if it is the configured inverter |
| Several inverters | Fail | Fails to set up |

The identity is read once when an entry is set up. Afterwards only the telemetry is polled.

## Telemetry

| Field | Divisor | Unit | Model attribute |
| --- | ---: | --- | --- |
| `pac` | 1 | W | `ac_power` |
| `eto` | 10 | kWh | `energy_total` |
| `etd` | 10 | kWh | `energy_today` |
| `fac` | 100 | Hz | `grid_frequency` |
| `tmp` | 10 | °C | `temperature` |
| `pf` | 100 | – | `power_factor` |
| `hto` | 1 | h | `working_hours` |
| `vpv[i]` × `ipv[i]` | 1000 | W | `mppt_power[i]` |

`vpv` and `ipv` are arrays with the voltage and current of each MPPT input. Of the values that count as not reported, only `0xFFFF` and `0x8000` apply to them.

Seen but not used: `flg`, `tim`, `sac`, `qac`, `wan`, `err`, `vac`, `iac`, `pac1`–`pac3`, `qac1`–`qac3`.

## Out of scope

The same API also answers for other devices. The integration does not request them, and nothing about them is implemented:

| Device | Request |
| --- | --- |
| The Wi-Fi stick (datalogger) itself | `/getdev.cgi` without `device` |
| Energy meter and submeters | `device=3` |
| Battery | `device=4` |

## Still to be validated

Fields listed as seen but not used have no established meaning or scaling; do not expose them without evidence. The same goes for these questions:

- Whether the values that count as not reported apply to every field. Applied to 32-bit counters, `0x8000` and `0xFFFF` are also legitimate readings (3276.8 and 6553.5 kWh at a divisor of 10), which would make a counter briefly unknown.
- Which counters are lifetime totals and which reset daily or on other occasions.
- Behavior while the inverter sleeps: whether the address still answers, and whether `vpv` and `ipv` are still reported.
- Whether an address can list more than one inverter in practice, and what such an installation would need.
- Whether every firmware reports a real, distinct `isn`. It identifies the config entry, the device and the entities.

Never commit raw payloads, serial numbers, site identifiers or public IP addresses. The simulator in `scripts/inverter_simulator.py` and the payloads in `tests/common.py` are synthetic and prove nothing about real firmware.
