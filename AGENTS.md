# Instructions for AI coding agents

This repository is a Home Assistant custom integration (domain `solplanet_inverter`) that reads telemetry from one Solplanet inverter over the local network. It is an alpha version. It targets Home Assistant 2026.12+ and Python 3.14.

Read [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for the architecture and [docs/PROTOCOL.md](docs/PROTOCOL.md) before touching anything that parses or requests data.

## Rules that are not negotiable

1. **One inverter, nothing else.** The integration is of type `device`, not `hub`: a config entry is one inverter and registers one device. Do not add batteries, meters, submeters, a datalogger (Wi-Fi stick) device, or support for several inverters at one address. An address that reports more than one inverter must fail in setup, in reconfiguration and when an entry is set up.
2. **Read-only.** Do not add services, entities or requests that write to the inverter until the feature has protocol documentation, a confirmation flow, safety limits and tests against real hardware. The client sends `GET` requests to `getdev.cgi` and `getdevdata.cgi` only.
3. **Never invent protocol facts.** No guessed register addresses, field names, scale factors, history parameters or device capabilities. If the evidence is missing, record the question under "Still to be validated" in `docs/PROTOCOL.md` and stop there.
4. **Never log or commit device data.** No raw responses, serial numbers, credentials, addresses or user payloads in logs, diagnostics, tests or documentation. Test payloads are synthetic.
5. **Keep identifiers stable.** The serial number of the inverter identifies the config entry and the device, and prefixes every entity unique ID. There is no migration yet, because no release is in use. Once one is, a change of a description key, of an identifier or of stored entry data needs a migration and a test for it.
6. **Do not lower the bar.** Coverage stays at 100%; do not remove tests, add `noqa` or `type: ignore` without a stated reason, or loosen a check to make it pass.

## Where things go

| Change | Place |
| --- | --- |
| A field, a scale factor, a "not reported" value | `models.py`, and `docs/PROTOCOL.md` |
| A request | `client.py`, the only module that does network I/O |
| The one-inverter rule | `client.py` (`get_inverter`), surfaced by `config_flow.py` and `coordinator.py` |
| How the inverter is identified and polled | `coordinator.py`, `entity.py` |
| A sensor | A description in `sensor.py`, plus its name in `strings.json`, `translations/en.json` and `translations/hu.json` |
| A setting | `config_flow.py`, translations |

Entities only read the coordinator's data; their properties do no I/O. Config entry data lives in `entry.runtime_data`, not in `hass.data`.

## Home Assistant 2026.12 conventions used here

Check the installed `homeassistant` package when unsure; do not rely on older habits.

- `async_setup_entry` and `async_unload_entry` return `None` and raise on failure; unload uses `async_unload_platforms_or_raise`.
- Schemas use `probatio`, not `voluptuous`.
- Overridden methods carry `@override`.
- Tests use `pytest-homeassistant`. Do not add `pytest-homeassistant-custom-component`.

## Before you finish

```bash
scripts/check          # always
scripts/check --e2e    # when a flow, a translation shown in a flow, or setup changed
```

Add or update tests for every behavior you change, written against states, registries and flows. Update `docs/` and the README when behavior, settings or commands change. When you change a UI string, change `strings.json`, `translations/en.json` and `translations/hu.json` together. The integration is translated into English and Hungarian only; `hu.json` is natural Hungarian and never contains English text. Do not add further languages unless asked.

Report what you ran and what failed. Do not claim a check passed that you did not run.
