# Solplanet Inverter for Home Assistant

A read-only Home Assistant integration that polls one Solplanet inverter over your local network and exposes its power and energy telemetry as sensors. Nothing leaves your network and nothing is ever written to the inverter.

This is an alpha version. It supports **a single inverter per address** and nothing else: no battery, no energy meter or submeter, and no device for the Wi-Fi stick.

Requires Home Assistant **2026.12** or newer.

## Installation

### Marketplace / HACS (recommended)

1. In Home Assistant, open the Marketplace (HACS) and add `https://github.com/attilaadam/solplanet-inverter-ha` as a custom repository of type **Integration**. Custom repositories need the Marketplace's GitHub connection.
2. Install **Solplanet Inverter** and restart Home Assistant.

### Manual

Copy `custom_components/solplanet_inverter` into the `custom_components` directory of your Home Assistant configuration and restart Home Assistant.

## Setup

Go to **Settings → Devices & services → Add integration** and choose **Solplanet Inverter**.

![The setup dialog asks for the host, the port and the polling interval](docs/images/setup.png)

| Field | Default | Meaning |
| --- | --- | --- |
| Host | – | Hostname or IP address of the inverter |
| Port | `8484` | Port of the inverter's local HTTP interface |
| Polling interval | `60` s | How often values are read; 30 to 86400 seconds |

Exactly one inverter must answer at the address:

- With **more than one inverter**, setup fails and nothing is added.
- With **no inverter**, the form reports it and can be submitted again.
- An inverter can only be added once, whatever its address.

Afterwards:

- **Configure** changes the polling interval.
- **Reconfigure** changes the address and the polling interval. The address must lead to the same inverter; it fails for another inverter and for an address with more than one, and then changes nothing.

To add a second inverter, add the integration again with that inverter's own address.

![The integration page lists the inverter as its one device](docs/images/integration.png)

The local interface is plain, unauthenticated HTTP. Keep the inverter on a trusted network and never expose it to the internet.

## Device and sensors

Each config entry is one device, the inverter, named after its model.

![The device page of the inverter with its sensors](docs/images/device.png)

The screenshots show a simulated inverter. Its sensors:

| Sensor | Unit |
| --- | --- |
| AC power | W |
| Total energy produced | kWh |
| Energy produced today | kWh |
| Grid frequency | Hz |
| Temperature | °C |
| Power factor | – |
| Operating hours | h |
| MPPT 1 to 3 power, for the inputs the inverter reports | W |

While the inverter does not answer, for instance at night, its sensors are unavailable; they keep their entity IDs and history. If Home Assistant starts while the inverter does not answer, setup is retried until it does.

A configured inverter fails to set up, with the reason shown on the integration page, when its address starts reporting more than one inverter or a different one.

### Energy dashboard

The energy sensors have the device class, unit and state class the Energy dashboard needs: add **Total energy produced** as solar production under **Settings → Dashboards → Energy**. History is kept by Home Assistant's recorder; the integration stores nothing itself.

Scale factors and counter resets were derived from a limited set of devices; see [docs/PROTOCOL.md](docs/PROTOCOL.md). Check the values against your own inverter before relying on them for billing.

## Languages

The integration is available in English and Hungarian. Home Assistant shows the English texts in every other language.

## Diagnostics

**Download diagnostics** on the integration page reports the state of the integration and the health of the last poll: whether it succeeded, which readings the inverter reported and how many MPPT inputs. It contains no telemetry, serial numbers or addresses.

## Troubleshooting

- **Failed to connect**: check that the host and port are right and that Home Assistant can reach the inverter (`http://<host>:8484/getdev.cgi?device=2` answers with JSON).
- **The device responded, but not like a Solplanet inverter**: something else is listening at that address.
- **No inverter was found at this address**: the address answers but lists no inverter yet; try again later.
- **More than one inverter was found at this address**: such an installation is not supported.
- For more detail, enable debug logging for the integration on its page under **Devices & services**. Responses of the inverter are never logged.

## Development

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for the environment, the architecture, the checks and how to run a local Home Assistant with the integration, also through the Marketplace. Guidance for AI coding agents is in [AGENTS.md](AGENTS.md).
