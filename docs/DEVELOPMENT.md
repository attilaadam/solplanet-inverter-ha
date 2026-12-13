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
| `scripts/inverter_simulator.py` | Simulates the local API of an inverter |
| `scripts/validate_project.py` | Checks what the linters cannot |
| `docs/` | This guide and the protocol notes |
| `.github/` | Workflows, issue and pull request templates |

## Architecture

All integration code is in `custom_components/solplanet_inverter/`. Each module depends only on the ones above it in this table.

| Module | Responsibility |
| --- | --- |
| `const.py` | Domain, defaults and limits |
| `models.py` | Decodes the inverter's JSON into frozen dataclasses. The only place with field names, scale factors and "not reported" values |
| `client.py` | The protocol boundary: all HTTP requests, read-only. Returns models, raises `SolplanetError` subclasses. `get_inverter` enforces the one-inverter rule |
| `coordinator.py` | Identifies the inverter once at setup, then polls its telemetry and publishes an `InverterData` |
| `entity.py` | Base entity: unique ID and the inverter's device |
| `sensor.py` | Sensor descriptions; adds the sensors of MPPT inputs as the inverter reports them |
| `config_flow.py` | Setup, reconfiguration and options. Schemas use `probatio` |
| `diagnostics.py` | Health of the last poll, without telemetry or identifiers |
| `__init__.py` | Sets up and unloads a config entry |

Things that must stay true:

- **Read-only.** The client only sends `GET` requests to `getdev.cgi` and `getdevdata.cgi`.
- **One inverter, one device.** The integration is of type `device`: a config entry is one inverter and registers one device. It has no hub, and no battery, meter, submeter or datalogger device. An address must report exactly one inverter: with several, the setup and reconfigure flows abort and a configured entry fails to set up; with none, the flows show an error and a configured entry retries.
- **Stable identifiers.** The serial number of the inverter is the unique ID of the config entry and the identifier of the device, and a unique ID of an entity is `<serial number>_<description key>`. Reconfiguration to another inverter is refused. Renaming a description key orphans users' entities.
- **Config entries.** Version 1: host and port in `data`, the polling interval in `options`. There is no migration yet: this is the first, alpha layout. Once a release is in use, a change of stored data or of identifiers needs `async_migrate_entry`, a higher `VERSION` and a test.
- **No guessing.** Field meanings and scale factors come from [PROTOCOL.md](PROTOCOL.md). Unknowns are listed there under "Still to be validated", not guessed in code.
- **Translations.** `strings.json` is the source; `translations/en.json` is identical to it, and `translations/hu.json`, the only other language, has the same keys and placeholders.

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
| `pytest` | Unit and integration tests in `tests/`; coverage must stay at 100% |
| `pytest e2e -p no:pytest_homeassistant` | End-to-end tests |

Hassfest and the HACS validation run in CI. Hassfest can also be run locally with Docker:

```bash
docker run --rm -v "$PWD":/github/workspace ghcr.io/home-assistant/hassfest
```

### Tests

`tests/` runs against an in-process Home Assistant from `pytest-homeassistant`. `tests/common.py` has `FakeInverter`, which answers the client's requests with synthetic payloads, and helpers to read sensor states. Tests set up a config entry and assert on states, registries and flows rather than on internals.

`e2e/` starts the simulator and a real Home Assistant as subprocesses and drives the frontend with Playwright: onboarding, addresses that are refused (no inverter, several inverters, an inverter added twice), setting up an inverter, an inverter that stops answering, options, diagnostics, reconfiguration and removal. The suite is ordered and takes about a minute. It needs real sockets, which the Home Assistant test plugin blocks, hence `-p no:pytest_homeassistant`.

## Running Home Assistant with the integration

In short, with a simulated inverter:

```bash
python scripts/inverter_simulator.py --port 8484 --config scripts/inverter_simulator.example.json
scripts/develop    # in a second terminal
```

Then open <http://localhost:8123>, create the user on the first start, and add **Solplanet Inverter** under **Settings → Devices & services** with host `127.0.0.1` and port `8484`. The sections below explain each part.

### The simulator

`scripts/inverter_simulator.py` imitates the read-only API of an inverter with synthetic values:

```bash
python scripts/inverter_simulator.py --port 8484 --config scripts/inverter_simulator.example.json
```

It listens on `127.0.0.1` unless `--host` says otherwise. The example file has the one inverter the integration supports. A copy with an empty `inverters` list, or with two inverters, simulates the addresses the integration refuses.

### Home Assistant with the working tree

```bash
scripts/develop
```

This starts Home Assistant on <http://localhost:8123> with a configuration in `.ha-config/solplanet-dev` that links the integration of the working tree. Restart Home Assistant after changing code. For a real inverter, add the integration with its address instead of the simulator's. `HA_HTTP_PORT=8124` selects another port when the configuration is first created.

### Installing through the Marketplace (HACS)

To test what a user gets, install from GitHub instead of linking the working tree:

1. Push the repository to GitHub. For the Marketplace to accept it, it must be public and have a description and topics; `hacs.json` and the manifest are already in place.
2. Start a clean Home Assistant without the integration:

   ```bash
   scripts/develop --no-integration
   ```

   Its configuration is in `.ha-config/solplanet-marketplace`.
3. In Home Assistant, open the Marketplace, connect it to GitHub, add the repository as a custom repository of type **Integration**, install it and restart Home Assistant.
4. Add the integration against the simulator or a real inverter.

Without a release the default branch is installed; with releases, the latest one.

## Continuous integration

| Workflow | Runs on | Does |
| --- | --- | --- |
| `ci.yml` | Pushes to `main`, pull requests | Lint and types; tests against the minimum, the pinned and the beta Home Assistant; end-to-end tests |
| `validate.yml` | Pushes, pull requests, daily | Hassfest and HACS validation |
| `codeql.yml` | Pushes, pull requests, weekly | Code scanning |
| `release.yml` | Tags `v*.*.*` | Checks the tag against the manifest and publishes a GitHub release, the thing the Marketplace installs. A tag with a suffix, such as `v0.1.0-alpha.1`, becomes a pre-release |

Nothing updates the development tools automatically: the integration has no runtime dependencies, so `requirements-dev.txt` is raised by hand. Raise `pytest-homeassistant` when a new Home Assistant is released; that is a Home Assistant update, so read the release notes first. Until then the `beta` job of `ci.yml` and the daily Hassfest run show whether a newer Home Assistant breaks the integration.

Repository settings to make after the first push:

- Secret: `CODECOV_TOKEN` for coverage uploads. Without it the upload is skipped; nothing else is affected.
- Enable private vulnerability reporting.
- Protect `main` and require the `CI` and `Validate` checks.
- Replace `@attilaadam` in `.github/CODEOWNERS` and in the manifest, and the repository URLs in the manifest and the README, if the repository lives elsewhere.

## Releasing

1. Set the new version in `custom_components/solplanet_inverter/manifest.json` and in `pyproject.toml`; `scripts/validate_project.py` fails when the two differ.
2. Merge to `main` with green checks.
3. Tag the commit `v<version>` and push the tag. The release workflow refuses a tag that does not match the manifest.
