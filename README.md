# Solplanet Inverter for Home Assistant

[![CI](https://github.com/attilaadam/solplanet-inverter-ha/actions/workflows/ci.yml/badge.svg)](https://github.com/attilaadam/solplanet-inverter-ha/actions/workflows/ci.yml)
[![Validate](https://github.com/attilaadam/solplanet-inverter-ha/actions/workflows/validate.yml/badge.svg)](https://github.com/attilaadam/solplanet-inverter-ha/actions/workflows/validate.yml)
[![License](https://img.shields.io/github/license/attilaadam/solplanet-inverter-ha)](LICENSE)

A read-only Home Assistant integration that polls a Solplanet inverter over your local network and exposes it as a device with sensors. Nothing leaves your network and nothing is ever written to the inverter.

Requires Home Assistant **2026.12** or newer.

<img src="docs/images/device.png" alt="The device page of an inverter, with its device info, sensors and diagnostic sensors" width="720">

The screenshots of the integration show a simulated inverter.

## Installation

### Marketplace (recommended)

The integration is not in the catalog of the Marketplace, so it is added from its link on GitHub:

1. In Home Assistant, open **Settings → Marketplace** and select **Add from link** at the top right.
2. Enter `https://github.com/attilaadam/solplanet-inverter-ha` as the **GitHub link** and select **Add**. If you are asked for a type, choose **Integration**. Adding from a link needs a GitHub connection: the Marketplace asks you to connect GitHub first if you have not done so yet.

   <img src="docs/images/marketplace.png" alt="The Add from a GitHub link dialog of the Marketplace, with the link of this repository" width="720">

3. Install **Solplanet Inverter** from its page in the Marketplace.
4. Restart Home Assistant.

### Manual

1. Download the source code of the [latest release](https://github.com/attilaadam/solplanet-inverter-ha/releases).
2. Copy its `custom_components/solplanet_inverter` directory into the `custom_components` directory of your Home Assistant configuration.
3. Restart Home Assistant.

## Setup

Go to **Settings → Devices & services → Add integration** and choose **Solplanet Inverter**. One entry is one inverter.

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=solplanet_inverter)

<img src="docs/images/setup.png" alt="The setup dialog, asking for the host of the inverter and the polling interval" width="480">

| Field | Default | Meaning |
| --- | --- | --- |
| Host | – | Hostname or IP address of the inverter |
| Polling interval | `60` s | How often values are read; 30 to 86400 seconds |

- The inverter is reached over HTTP on port `8484`.
- If one inverter is reported at the address, that inverter is added. If several are, you choose which one to add; add the integration again for each of the others. Inverters that are already added are not offered.

<img src="docs/images/choose-inverter.png" alt="The dialog that asks which inverter at the address to add" width="480">

- An address that reports no inverter cannot be added: there is nothing to add yet. Try again when the inverter is switched on.
- An inverter can only be added once, whatever its address.

Afterwards, on the page of the integration:

<img src="docs/images/integration.png" alt="The page of the integration, with one inverter as its device" width="720">

- **Configure** changes the polling interval.
- **Reconfigure** changes the host and the polling interval, for instance after the inverter got a new address from a new router. The same inverter must be reported at the new address; otherwise nothing is changed, and the form says whether the address reports no inverter at all or only other ones.

Keep the inverter on a trusted network and never expose it to the internet: its local interface is unauthenticated.

## The device and its sensors

An entry has one device, the inverter. It is named after its model and identified by its own serial number; the device page shows the model, the serial number and the firmware versions, each with its role, as in `Master: … / Slave: … / Security: …`.

The inverter only gets the sensors it reports values for: a single-phase inverter has no sensors for phases 2 and 3.

| Sensor | Unit |
| --- | --- |
| Status (waiting, normal, fault, checking) | – |
| Error, as text: no error, grid lost, insulation fault and so on, or unknown error for a code without a known meaning | – |
| AC power | W |
| Apparent power | VA |
| Reactive power | var |
| Power factor | – |
| Total energy produced | kWh |
| Energy produced today | kWh |
| Grid frequency | Hz |
| Temperature | °C |
| Operating hours | h |
| Phase 1 to 3 voltage, current, power and reactive power | V, A, W, var |
| MPPT voltage, current and power, for every input the inverter reports | V, A, W |

| Diagnostic sensor | Unit |
| --- | --- |
| Master firmware, Slave firmware, Security firmware | – |
| Warning code | – |

The error is shown in your language, like the status, and its changes are recorded in the activity of the device:

<img src="docs/images/error.png" alt="The activity of the device, which records the error and the status of the inverter as text" width="320">

### Sleeping, unreachable and unlisted inverters

- While the inverter cannot be reached, every sensor is unavailable. If Home Assistant starts in that time, setup is retried until the inverter answers.
- While the inverter is not reported at its address, every sensor is unavailable too, and setup is retried. The reason on the integration page and in the log says whether the address reports no inverter at all or others but not this one.
- While the inverter is reported but does not answer for its telemetry, only the telemetry sensors are unavailable. Readings a sleeping inverter does not report are unknown. Sensors keep their entity IDs and history throughout.
- An inverter that sleeps while it is set up gets its sensors when it wakes up.

### Energy dashboard

The energy sensors have the device class, unit and state class the Energy dashboard needs. Under **Settings → Dashboards → Energy**, use **Total energy produced** as solar production.

History is kept by Home Assistant's recorder; the integration stores nothing itself. A lifetime counter that briefly reads zero is shown as unknown instead of corrupting the statistics.

Scale factors, signs and counter resets were derived from a limited set of devices; see [docs/PROTOCOL.md](docs/PROTOCOL.md). Check the values against your own system before relying on them for billing.

## Languages

The integration is available in Arabic, Chinese (Simplified and Traditional), Danish, Dutch, English, Finnish, French, German, Hungarian, Italian, Norwegian Bokmål, Polish, Spanish and Swedish. Home Assistant shows the English texts in every other language.

## Diagnostics

**Download diagnostics** on the integration page reports the state of the entry and the last poll: whether it succeeded, and the values the inverter reported, among them its model, firmware versions and readings. The host and the serial number are redacted.

## Troubleshooting

- **Failed to connect**: check the host and that Home Assistant can reach the inverter. `http://<host>:8484/getdev.cgi?device=2` answers with JSON in a browser.
- **The device responded, but not like a Solplanet inverter**: something else is listening at that address.
- **No inverter is reported at this address**: the inverter is off or asleep. The address answers, so it is right.
- **Inverters are reported at this address, but not the configured one**: the address leads to another inverter, or the inverter was replaced. Add the other inverter as a new entry.
- **A sensor is missing**: it is only added once the inverter reports a value for it.
- For more detail, enable debug logging for the integration on its page under **Devices & services**. Responses of the inverter are never logged.

## Development

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for the environment, the architecture, the checks and how to run a local Home Assistant with the integration, also through the Marketplace. Guidance for AI coding agents is in [AGENTS.md](AGENTS.md).
