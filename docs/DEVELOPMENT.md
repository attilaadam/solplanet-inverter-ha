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
| `scripts/inverter_simulator.py` | Simulates the local API of a Wi-Fi stick and the devices behind it |
| `scripts/validate_project.py` | Checks what the linters cannot |
| `docs/` | This guide and the protocol notes |
| `.github/` | Workflows, issue and pull request templates |

## Architecture

All integration code is in `custom_components/solplanet_inverter/`. Each module depends only on the ones above it in this table.

| Module | Responsibility |
| --- | --- |
| `const.py` | Domain, defaults and limits |
| `models.py` | Decodes the stick's JSON into frozen dataclasses. The only place with field names, scale factors, state codes and "not reported" values |
| `client.py` | The protocol boundary: all HTTP requests, read-only, over HTTP on the stick's port. Returns models, raises `SolplanetError` subclasses |
| `data.py` | `SolplanetData`: what one poll returns about the inverter and its stick |
| `lifetime_counters.py` | Remembers lifetime counters across polls, to drop one that fell back to zero |
| `device.py` | Registers the inverter as the device of the entry, with its firmware versions named by their role |
| `coordinator.py` | Polls the stick for the inverter of the entry: fails while the stick does not list it, publishes a `SolplanetData` and registers the device |
| `entity.py` | Base entity: unique ID, device, and availability from its part of the poll |
| `sensor.py` | Sensor descriptions for the inverter and for its stick; adds a sensor once a value is reported for it |
| `config_flow.py` | Setup with the choice of an inverter, reconfiguration and options. Schemas use `probatio` |
| `diagnostics.py` | Health of the last poll as flags and counts, without telemetry or identifiers |
| `__init__.py` | Sets up and unloads a config entry |

Things that must stay true:

- **Read-only.** The client only sends `GET` requests to `getdev.cgi`, `getdevdata.cgi` and `wlanget.cgi`.
- **One inverter, one device.** The integration is of type `device`: a config entry is one inverter, and the inverter is its only device. The Wi-Fi stick is how the inverter is reached, not a device: what it reports about itself is shown as diagnostic sensors of the inverter. Batteries, energy meters and submeters are not supported, and neither are HTTPS or another port than the stick's.
- **The inverter has to be listed.** Setup refuses a stick that lists no inverter and asks which inverter to add when it lists several. Reconfiguration only accepts an address whose stick lists the inverter of the entry. A poll fails while the stick does not list it. A stick that lists no inverter and one that lists only other inverters are always reported as different errors.
- **Only sensors that report.** A sensor is added once a value is reported for it, or right away if it is already registered.
- **Secrets stay unread.** The fields `key`, `pdk`, `ser`, `host`, `port` and `status` of the stick identity are never read into a model, logged or exported.
- **Stable identifiers.** The serial number of the inverter (`isn`) is the unique ID of the config entry and the identifier of its device. A unique ID of an entity is `<inverter serial>_<description key>`. Renaming a description key orphans users' entities.
- **Config entries.** Version 1: the host in `data`, the polling interval in `options`. There is no migration yet: this is the first, alpha layout. Once a release is in use, a change of stored data or of identifiers needs `async_migrate_entry`, a higher `VERSION` and a test.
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

`tests/` runs against an in-process Home Assistant from `pytest-homeassistant`. `tests/common.py` has `FakeDongle`, which answers the client's requests with synthetic payloads for a stick and its inverters, and helpers to read sensor states. Tests set up a config entry and assert on states, registries and flows rather than on internals.

`e2e/` starts the simulator and a real Home Assistant as subprocesses and drives the frontend with Playwright: onboarding and the Energy panel, a stick that lists no inverter, the only inverter of a stick, the choice among several inverters, a sleeping inverter, an inverter the stick stops listing, a stick that stops answering, options, diagnostics, reconfiguration, an address that does not list the inverter, and removal. The suite is ordered and takes about a minute. The simulator listens on port 8484, the only port the integration uses, so that port has to be free. It needs real sockets, which the Home Assistant test plugin blocks, hence `-p no:pytest_homeassistant`.

## Running Home Assistant with the integration

In short, with a simulated stick:

```bash
python scripts/inverter_simulator.py --port 8484 --config scripts/inverter_simulator.example.json
scripts/develop    # in a second terminal
```

Then open <http://localhost:8123>, create the user on the first start, and add **Solplanet Inverter** under **Settings → Devices & services** with host `127.0.0.1`. The simulator has to listen on port 8484, the only port the integration uses. The example lists two inverters, so the setup asks which one to add. The sections below explain each part.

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

Devices that are not installed answer like a stick without them: with zeros. The example file has two inverters, one of them with a battery, and a meter. The integration only reads the inverters; the batteries and the meters are simulated for the requests the integration does not send.

The file is read again whenever it changes, so devices can be added, put to sleep or removed while the simulator runs; a file that became invalid is reported and ignored.

`--https` serves HTTPS, as sticks with newer firmware do, with a new self-signed certificate; `--cert` and `--key` name another certificate and its key. The integration does not support such a stick, so this only serves to see how it fails:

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
