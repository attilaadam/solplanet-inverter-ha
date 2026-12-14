# Development

## Environment

The integration targets Home Assistant 2026.12 and newer, on Python 3.14.

Open the repository in the dev container (`.devcontainer/`): its features install the system packages, and creating the container installs the Python toolchain and Chromium. To set the environment up by hand instead, create and activate a virtual environment first, because Home Assistant refuses to start outside a virtual environment or a container:

```bash
scripts/setup          # development tools, and Chromium for the end-to-end tests
pre-commit install     # optional
```

`pytest-homeassistant` is the only test dependency on Home Assistant: it pins the `homeassistant` release of the same version together with pytest and its plugins, and provides the `hass` fixtures. Changing its version in `requirements-dev.txt` changes the Home Assistant release the project is developed against.

## Repository layout

| Path | Contents |
| --- | --- |
| `custom_components/solplanet_inverter/` | The integration; the only directory users install |
| `tests/` | Unit and integration tests |
| `e2e/` | End-to-end tests with Playwright |
| `scripts/setup` | Installs the development environment |
| `scripts/check` | Runs every check that CI runs |
| `scripts/develop` | Runs a local Home Assistant |
| `scripts/inverter_simulator.py` | Simulates the local API of a Wi-Fi stick and its devices |
| `scripts/validate_project.py` | Checks what the linters cannot |
| `docs/` | This guide and the protocol notes |
| `.github/` | Workflows, issue and pull request templates |

## Architecture

All integration code is in `custom_components/solplanet_inverter/`. Each module depends only on the ones above it in this table.

| Module | Responsibility |
| --- | --- |
| `const.py` | Domain, defaults and limits |
| `models.py` | Decodes the stick's JSON into frozen dataclasses. The only place with field names, scale factors, state codes and "not reported" values. Also decides from telemetry whether a battery or a meter exists |
| `client.py` | The protocol boundary: all HTTP requests, read-only. Returns models, raises `SolplanetError` subclasses |
| `connection.py` | `Connection`: the address of a stick as a config entry stores it. Builds the client for it |
| `data.py` | `SolplanetData`: what one poll returns, per device |
| `lifetime_counters.py` | Remembers lifetime counters across polls, to drop one that fell back to zero |
| `devices.py` | Device identifiers, and `SolplanetDevices`: registers the devices of a stick, knows which were found to exist and which a poll reports |
| `coordinator.py` | Identifies the stick at setup, then polls it: decides what is requested when, finds the devices and publishes a `SolplanetData` |
| `entity.py` | Base entity: unique ID, device, and availability from its part of the poll |
| `sensor.py` | Sensor descriptions per device type; adds a sensor once its device reports a value for it |
| `config_flow.py` | Setup with protocol detection, reconfiguration and options. Schemas use `probatio` |
| `diagnostics.py` | Health of the last poll as flags and counts, without telemetry or identifiers |
| `__init__.py` | Sets up and unloads a config entry; decides whether a device may be deleted |

Things that must stay true:

- **Read-only.** The client only sends `GET` requests to `getdev.cgi`, `getdevdata.cgi` and `wlanget.cgi`.
- **A hub.** The integration is of type `hub`: a config entry is one Wi-Fi stick. Its devices are the stick, every inverter the stick lists (via the stick), the battery of an inverter (via the inverter), and the energy meter and the submeter (via the stick).
- **Only devices that exist.** A battery, the meter and the submeter get a device and entities only once their telemetry shows them; see "Which devices exist" in [PROTOCOL.md](PROTOCOL.md). A sensor is added once its device reports a value for it, or right away if it is already registered. Nothing is added just because the stick answers a request.
- **Devices come and go.** New devices are added by a poll, without a reload. A device that is no longer reported is never removed automatically, because it may be asleep; its entities are unavailable, and the user can delete it once it is not reported, after which the entry reloads.
- **Secrets stay unread.** The fields `key`, `pdk`, `ser`, `host`, `port` and `status` of the stick identity are never read into a model, logged or exported.
- **Stable identifiers.** The serial number of the stick (`psn`) is the unique ID of the config entry. Device identifiers are `<psn>` for the stick, `<inverter serial>` for an inverter, `<inverter serial>_battery` for its battery, `<psn>_meter` and `<psn>_submeter`. A unique ID of an entity is `<device identifier>_<description key>`. Reconfiguration to another stick is refused. Renaming a description key orphans users' entities.
- **Config entries.** Version 1: host, port, `ssl` and `verify_ssl` in `data`, the polling interval in `options`. There is no migration yet: this is the first, alpha layout. Once a release is in use, a change of stored data or of identifiers needs `async_migrate_entry`, a higher `VERSION` and a test.
- **No guessing.** Field meanings and scale factors come from [PROTOCOL.md](PROTOCOL.md). Unknowns are listed there under "Still to be validated", not guessed in code.
- **Translations.** `strings.json` is the source; `translations/en.json` is identical to it. The other languages are `ar`, `da`, `de`, `es`, `fi`, `fr`, `hu`, `it`, `nb`, `nl`, `pl`, `sv`, `zh-Hans` and `zh-Hant`: each has the same keys and placeholders and is written entirely in its own language.

## Checks

```bash
scripts/check          # Ruff, formatting, mypy, project validation, tests with coverage
scripts/check --e2e    # the above, then the end-to-end suite
```

Individually:

| Command | Checks |
| --- | --- |
| `ruff check .` and `ruff format .` | Lint and formatting |
| `mypy` | Strict typing of the integration and the scripts |
| `python scripts/validate_project.py` | Translations, version consistency, project identity |
| `pytest` | Unit and integration tests in `tests/`; coverage must stay above 90% |
| `pytest e2e -p no:pytest_homeassistant` | End-to-end tests |

Hassfest and the HACS validation run in CI. Hassfest can also be run locally with Docker:

```bash
docker run --rm -v "$PWD":/github/workspace ghcr.io/home-assistant/hassfest
```

### Tests

`tests/` runs against an in-process Home Assistant from `pytest-homeassistant`. `tests/common.py` has `FakeDongle`, which answers the client's requests with synthetic payloads for a stick, its inverters, batteries and meters, and helpers to read sensor states. Tests set up a config entry and assert on states, registries and flows rather than on internals.

`e2e/` starts the simulator and a real Home Assistant as subprocesses and drives the frontend with Playwright: onboarding and the Energy panel, adding a stick that lists no inverter yet, inverters, a battery and meters that appear while Home Assistant runs, a sleeping inverter, a device that disappears and is deleted, a stick that stops answering, options, diagnostics, reconfiguration to HTTPS, an address that leads to another stick, and removal. The suite is ordered and takes a few minutes. It needs real sockets, which the Home Assistant test plugin blocks, hence `-p no:pytest_homeassistant`.

## Running Home Assistant with the integration

In short, with a simulated stick:

```bash
python scripts/inverter_simulator.py --port 8484 --config scripts/inverter_simulator.example.json
scripts/develop    # in a second terminal
```

Then open <http://localhost:8123>, create the user on the first start, and add **Solplanet Inverter** under **Settings → Devices & services** with host `127.0.0.1`. The sections below explain each part.

### The simulator

`scripts/inverter_simulator.py` imitates the read-only API of a Wi-Fi stick and the devices behind it with synthetic values:

```bash
python scripts/inverter_simulator.py --port 8484 --config scripts/inverter_simulator.example.json
```

It listens on `127.0.0.1` unless `--host` says otherwise. The JSON file describes what is simulated; every part is optional:

```json
{
  "dongle": {"serial": "STICK-001", "wifi": {"ssid": "Example network", "signal": -62}},
  "inverters": [
    {"serial": "INV-001", "model": "ASW5000-S"},
    {"serial": "INV-002", "model": "ASW8K-H", "battery": true, "sleeping": false}
  ],
  "meter": true,
  "submeter": false
}
```

| Field | Meaning |
| --- | --- |
| `dongle` | The stick: `serial`, `name`, `model`, and `wifi` with `ssid` and a negative `signal`. `"wifi": null` simulates a stick without the network request |
| `inverters` | The inverters the stick lists, each with a unique `serial` and a `model`. `battery` gives an inverter a battery; while `sleeping`, it is listed but reports nothing |
| `meter`, `submeter` | Whether an energy meter and a submeter are installed. A submeter needs a meter |

Devices that are not installed answer like a stick without them: with zeros. The example file has two inverters, one of them with a battery, and a meter.

The file is read again whenever it changes, so devices can be added, put to sleep or removed while the simulator runs; a file that became invalid is reported and ignored.

`--https` serves HTTPS, as sticks with newer firmware do, with a new self-signed certificate; `--cert` and `--key` name another certificate and its key. Use `--port 443`, or enter the port in the setup form:

```bash
python scripts/inverter_simulator.py --https --port 8443 --config scripts/inverter_simulator.example.json
```

### Home Assistant with the working tree

```bash
scripts/develop
```

This starts Home Assistant on <http://localhost:8123> with its configuration in `.ha-config`, where the integration of the working tree is linked. Its `configuration.yaml` is the only file of that directory in the repository; it enables `frontend:`, `diagnostics:`, `energy:`, `history:` and `logbook:`, so that the Energy dashboard is there. Everything else Home Assistant writes there is ignored by git. Restart Home Assistant after changing code. For a real stick, add the integration with its address instead of the simulator's.

### Installing through the Marketplace (HACS)

To test what a user gets, install from GitHub instead of linking the working tree:

1. Push the repository to GitHub. For the Marketplace to accept it, it must be public and have a description and topics; `hacs.json` and the manifest are already in place.
2. Start a clean Home Assistant without the integration, in a directory of its own:

   ```bash
   python -m homeassistant -c /tmp/solplanet-marketplace
   ```

3. In Home Assistant, open the Marketplace, connect it to GitHub, add the repository as a custom repository of type **Integration**, install it and restart Home Assistant.
4. Add the integration against the simulator or a real stick.

Without a release the default branch is installed; with releases, the latest one.

## Continuous integration

| Workflow | Runs on | Does |
| --- | --- | --- |
| `ci.yml` | Pushes to `main`, pull requests | Lint and types; tests against the minimum, the pinned and the beta Home Assistant; end-to-end tests |
| `validate.yml` | Pushes, pull requests, daily | Hassfest and HACS validation |
| `codeql.yml` | Pushes, pull requests, weekly | Code scanning |
| `release.yml` | Tags `v*.*.*` | Checks the tag against the version in `manifest.json` and in `pyproject.toml`, and publishes a GitHub release, the thing the Marketplace installs. A tag with a suffix, such as `v0.1.0-alpha.1`, becomes a pre-release |

Nothing updates the development tools automatically: the integration has no runtime dependencies, so `requirements-dev.txt` is raised by hand. Raise `pytest-homeassistant` when a new Home Assistant is released; that is a Home Assistant update, so read the release notes first. Until then the `beta` job of `ci.yml` and the daily Hassfest run show whether a newer Home Assistant breaks the integration.

Repository settings to make after the first push:

- Secret: `CODECOV_TOKEN` for coverage uploads. Without it the upload is skipped; nothing else is affected.
- Enable private vulnerability reporting.
- Protect `main` and require the `CI` and `Validate` checks.
- Replace `@attilaadam` in `.github/CODEOWNERS` and in the manifest, and the repository URLs in the manifest and the README, if the repository lives elsewhere.

## Releasing

1. Set the new version in `custom_components/solplanet_inverter/manifest.json` and in `pyproject.toml`, by hand or with `cz bump`, which derives it from the commit messages, writes both files and `CHANGELOG.md`, and creates the tag; `scripts/validate_project.py` fails when the two differ.
2. Merge to `main` with green checks.
3. Tag the commit `v<version>` and push the tag. The release workflow refuses a tag that does not match the version in `manifest.json` and in `pyproject.toml`.
