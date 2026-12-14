# Instructions for AI coding agents

This repository is a Home Assistant custom integration (domain `solplanet_inverter`) that reads telemetry from the Wi-Fi stick (data logger) of a Solplanet system over the local network, and from the inverters, batteries and energy meters behind it. It is an alpha version. It targets Home Assistant 2026.12+ and Python 3.14.

Read [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for the architecture and [docs/PROTOCOL.md](docs/PROTOCOL.md) before touching anything that parses or requests data.

## Rules that are not negotiable

1. **A hub of devices that actually exist.** The integration is of type `hub`: a config entry is one Wi-Fi stick, identified by its serial number `psn`. Its devices are the stick, every inverter the stick lists, the battery of an inverter, the energy meter and the submeter. Only devices that actually exist get a device and entities: a battery, the meter and the submeter are added once their telemetry shows them, never just because the stick answers the request, and a sensor is added once its device reports a value for it. Devices appear without a reload; a device that is no longer reported becomes unavailable and is only removed by the user.
2. **Read-only.** Do not add services, entities or requests that write to the stick or its devices until the feature has protocol documentation, a confirmation flow, safety limits and tests against real hardware. The client sends `GET` requests to `getdev.cgi`, `getdevdata.cgi` and `wlanget.cgi` only.
3. **Never invent protocol facts.** No guessed register addresses, field names, scale factors, state codes, history parameters or device capabilities. If the evidence is missing, record the question under "Still to be validated" in `docs/PROTOCOL.md` and stop there.
4. **Never read the stick's secrets, never log or commit device data.** The fields `key`, `pdk` and `ser` of the stick identity, and its cloud fields `host`, `port` and `status`, are never read into a model. No raw responses, serial numbers, credentials, addresses, network names or user payloads in logs, diagnostics, tests or documentation. Test payloads are synthetic.
5. **Keep identifiers stable.** The serial number of the stick identifies the config entry. Device identifiers are `<psn>`, `<inverter serial>`, `<inverter serial>_battery`, `<psn>_meter` and `<psn>_submeter`, and each prefixes the unique IDs of its entities: `<identifier>_<description key>`. There is no migration yet, because no release is in use. Once one is, a change of a description key, of an identifier or of stored entry data needs a migration and a test for it.
6. **Do not lower the bar.** Coverage stays above 90%; do not remove tests, add `noqa` or `type: ignore` without a stated reason, or loosen a check to make it pass.
7. **One-line docstrings, no comments.** Every module, class, function and method has a one-line docstring that says what it is for; test functions are named after what they check and have none. There are no multi-line docstrings and no comments, apart from the stated reason of a `noqa` or `type: ignore`. Whatever else needs explaining is expressed through names and small functions.

## Where things go

| Change | Place |
| --- | --- |
| A field, a scale factor, a state code, a "not reported" value | `models.py`, and `docs/PROTOCOL.md` |
| Whether a battery or a meter exists | `models.py` (`is_present`, `is_reporting`), used by `coordinator.py` |
| A request | `client.py`, the only module that does network I/O |
| What is polled when | `coordinator.py` |
| What a poll returns | `data.py` |
| A device identifier, how a device is registered, which devices a poll reports | `devices.py` |
| How a config entry stores the address, how the client is built from it | `connection.py` |
| A sensor | A description in `sensor.py`, plus its name in `strings.json` and in every file of `translations/` |
| A setting | `config_flow.py`, translations |
| Whether a device may be deleted | `__init__.py` (`async_remove_config_entry_device`) |

Entities only read the coordinator's data; their properties do no I/O. Config entry data lives in `entry.runtime_data`, not in `hass.data`.

## Home Assistant 2026.12 conventions used here

Check the installed `homeassistant` package when unsure; do not rely on older habits.

- `async_setup_entry` and `async_unload_entry` return `None` and raise on failure; unload uses `async_unload_platforms_or_raise`.
- Schemas use `probatio`, not `voluptuous`.
- Overridden methods carry `@override`.
- A device refers to its parent with `via_device_id`, so `devices.py` registers devices itself, parents first; entities only name their device's identifier.
- Tests use `pytest-homeassistant`. Do not add `pytest-homeassistant-custom-component`.

## Before you finish

```bash
scripts/check          # always
scripts/check --e2e    # when a flow, a translation shown in a flow, setup or the simulator changed
```

Add or update tests for every behavior you change, written against states, registries and flows. Update `docs/` and the README when behavior, settings or commands change.

When you change a UI string, change `strings.json`, `translations/en.json` (identical to it) and every other file of `translations/` together: `ar`, `da`, `de`, `es`, `fi`, `fr`, `hu`, `it`, `nb`, `nl`, `pl`, `sv`, `zh-Hans` and `zh-Hant`. Each file is written entirely and naturally in its own language and never contains English text, apart from names and abbreviations that the language does not translate. `scripts/validate_project.py` checks the keys and the placeholders. Do not add further languages unless asked.

Report what you ran and what failed. Do not claim a check passed that you did not run.
