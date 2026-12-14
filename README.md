# Solplanet Inverter for Home Assistant

A read-only Home Assistant integration that polls the Wi-Fi stick (data logger) of a Solplanet system over your local network and exposes the inverters, batteries and energy meters behind it as devices with sensors. Nothing leaves your network and nothing is ever written to the stick or to the devices.

This is an alpha version.

Requires Home Assistant **2026.12** or newer.

## Installation

### Marketplace / HACS (recommended)

1. In Home Assistant, open the Marketplace (HACS) and add `https://github.com/attilaadam/solplanet-inverter-ha` as a custom repository of type **Integration**. Custom repositories need the Marketplace's GitHub connection.
2. Install **Solplanet Inverter** and restart Home Assistant.

### Manual

Copy `custom_components/solplanet_inverter` into the `custom_components` directory of your Home Assistant configuration and restart Home Assistant.

## Setup

Go to **Settings → Devices & services → Add integration** and choose **Solplanet Inverter**. One entry is one Wi-Fi stick; everything connected to the stick is added automatically.

| Field | Default | Meaning |
| --- | --- | --- |
| Host | – | Hostname or IP address of the Wi-Fi stick |
| Protocol | Detect automatically | Older sticks answer over HTTP, newer ones over HTTPS. Automatic detection tries HTTP first, then HTTPS |
| Port | empty | Leave empty for the usual port: `8484` for HTTP, `443` for HTTPS |
| Verify the certificate | off | Only applies to HTTPS. Sticks use a self-signed certificate, so leave this off unless you installed your own |
| Polling interval | `60` s | How often values are read; 30 to 86400 seconds |

- A stick can only be added once, whatever its address.
- A stick that lists no inverter yet, for instance at night, can be added; its inverters appear when it reports them.
- To add the devices of a second stick, add the integration again with that stick's address.

Afterwards:

- **Configure** changes the polling interval.
- **Reconfigure** changes the address, the protocol, the port and the polling interval. The address must lead to the same stick; for another stick it fails and changes nothing.

Keep the stick on a trusted network and never expose it to the internet: its local interface is unauthenticated, also over HTTPS.

## Devices and sensors

Only devices that actually exist are added, and a device only gets the sensors it reports values for: a single-phase inverter has no sensors for phases 2 and 3, and a stick without an energy meter has no meter device.

| Device | Added when |
| --- | --- |
| Wi-Fi stick | Always; it is the hub of the entry |
| Inverter | The stick lists it. Named after its model |
| Battery | The telemetry of its inverter's battery shows a reading other than zero |
| Energy meter | The meter's telemetry shows a reading other than zero |
| Energy submeter | The stick says a submeter is enabled and its telemetry shows a reading other than zero |

Devices are found when the entry is set up, when a new inverter appears, and otherwise within ten minutes; no reload is needed. A device that was found once is kept, also while it reports nothing.

### Wi-Fi stick

| Sensor | Unit |
| --- | --- |
| Protocol version | – |
| Wi-Fi network | – |
| Wi-Fi signal strength | dBm |

The device page also shows the stick's model, serial number, hardware and software version.

### Inverter

| Sensor | Unit |
| --- | --- |
| Status (waiting, normal, fault, checking) | – |
| Error code, Warning code | – |
| Master firmware, Slave firmware, Security firmware | – |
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

### Battery

| Sensor | Unit |
| --- | --- |
| Status (idle, charging, discharging, fault) | – |
| Communication status | – |
| Work mode (self-consumption, reserve power, custom, time of use, off-grid) | – |
| State of charge, State of health | % |
| Minimum and Maximum state of charge | % |
| Voltage, Current, Power, Temperature | V, A, W, °C |
| Charge and Discharge current limit | A |
| Energy charged, Energy discharged | kWh |
| AC energy for charging, AC energy for discharging | kWh |
| AC charge today, Total AC charge | kWh |
| PV power, PV energy today, Total PV energy | W, kWh |
| EPS voltage, current, frequency, power and reactive power | V, A, Hz, W, var |
| EPS energy today, Total EPS energy | kWh |
| EPS phase 1 to 3 voltage, current, power and reactive power | V, A, W, var |

### Energy meter and submeter

| Sensor | Unit |
| --- | --- |
| Power | W |
| Energy imported today, Energy exported today | kWh |
| Total energy imported, Total energy exported | kWh |

### Sleeping, unreachable and removed devices

- While the stick cannot be reached, every sensor is unavailable. If Home Assistant starts in that time, setup is retried until the stick answers.
- While one device does not answer, only its sensors are unavailable. Readings a sleeping inverter does not report are unknown. Sensors keep their entity IDs and history throughout.
- An inverter that sleeps while it is first seen gets its sensors when it wakes up.
- A device that the stick no longer reports stays, unavailable, because it may only be asleep. If it is gone for good, delete it on its device page; that is possible once it is no longer reported. It is added again if it comes back.
- An entry fails to set up, with the reason shown on the integration page, when a different stick answers at its address.

### Energy dashboard

The energy sensors have the device class, unit and state class the Energy dashboard needs. Under **Settings → Dashboards → Energy**:

| Energy dashboard | Sensor |
| --- | --- |
| Solar production | **Total energy produced** of each inverter |
| Grid consumption | **Total energy imported** of the energy meter |
| Return to grid | **Total energy exported** of the energy meter |
| Battery, energy going in | **Energy charged** of the battery |
| Battery, energy coming out | **Energy discharged** of the battery |

History is kept by Home Assistant's recorder; the integration stores nothing itself. A lifetime counter that briefly reads zero is shown as unknown instead of corrupting the statistics.

Scale factors, signs and counter resets were derived from a limited set of devices; see [docs/PROTOCOL.md](docs/PROTOCOL.md). Check the values against your own system before relying on them for billing.

## Languages

The integration is available in Arabic, Chinese (Simplified and Traditional), Danish, Dutch, English, Finnish, French, German, Hungarian, Italian, Norwegian Bokmål, Polish, Spanish and Swedish. Home Assistant shows the English texts in every other language.

## Diagnostics

**Download diagnostics** on the integration page reports the state of the entry and the health of the last poll: whether it succeeded, how many devices of each kind there are and which readings each of them reported. It only contains flags and counts: no telemetry, serial numbers, addresses or network names.

## Troubleshooting

- **Failed to connect**: check the host and that Home Assistant can reach the stick. `http://<host>:8484/getdev.cgi` or, for newer sticks, `https://<host>/getdev.cgi` answers with JSON in a browser.
- **A stick that only answers over HTTPS**: leave **Protocol** on automatic detection and **Port** empty, or choose HTTPS. Leave **Verify the certificate** off.
- **The device responded, but not like a Solplanet Wi-Fi stick**: something else is listening at that address or port.
- **No inverter appears**: the stick lists no inverter yet, usually because the inverters sleep; they are added when the stick reports them.
- **A device or a sensor is missing**: it is only added once it reports a value other than nothing; a battery or a meter can take up to ten minutes to be found.
- **A device is gone and should disappear**: delete it on its device page. This is refused while the stick still reports the device, and while the integration is starting.
- For more detail, enable debug logging for the integration on its page under **Devices & services**. Responses of the stick are never logged.

## Development

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for the environment, the architecture, the checks and how to run a local Home Assistant with the integration, also through the Marketplace. Guidance for AI coding agents is in [AGENTS.md](AGENTS.md).
