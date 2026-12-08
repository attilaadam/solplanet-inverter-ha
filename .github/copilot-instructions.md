# AI coding agent instructions

The full instructions are in [AGENTS.md](../AGENTS.md); the architecture is in [docs/DEVELOPMENT.md](../docs/DEVELOPMENT.md). In short:

- The integration is one inverter: type `device`, one device per config entry. Do not add batteries, meters, submeters, a datalogger (Wi-Fi stick) device or a hub.
- An address must report exactly one inverter. With more than one, setup, reconfiguration and the setup of a configured entry fail.
- The integration is read-only. Do not add write or control features.
- Treat `custom_components/solplanet_inverter/client.py` as the protocol boundary: all network I/O is asynchronous and happens there. Field names and scale factors live in `models.py` only. Entity properties are memory-only.
- Never invent field names, scale factors or device capabilities; they come from `docs/PROTOCOL.md`.
- Never log raw responses, credentials, serial numbers or user-provided payloads.
- Energy entities need the correct device class, unit and state class. Confirm counter reset semantics from protocol evidence before changing them.
- Keep unique IDs stable: they are built from the serial number of the inverter. There is no migration yet; once a release is in use, change identifiers or stored data only through an explicit, tested migration.
- Keep setup, reconfiguration, options and the one-inverter rule covered by tests, and coverage at 100%. Never lower the threshold.
- Keep `strings.json`, `translations/en.json` and `translations/hu.json` structurally consistent; `hu.json` is in Hungarian, never English. These are the only two languages.
- Follow the Home Assistant 2026.12 conventions: `probatio` schemas, `@override`, entry setup functions returning `None`, tests on `pytest-homeassistant`.
- Run `scripts/check` before submitting; Hassfest runs in CI.
