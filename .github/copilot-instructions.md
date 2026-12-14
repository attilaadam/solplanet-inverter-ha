# AI coding agent instructions

The full instructions are in [AGENTS.md](../AGENTS.md); the architecture is in [docs/DEVELOPMENT.md](../docs/DEVELOPMENT.md). In short:

- The integration is a hub: type `hub`, one Wi-Fi stick (data logger) per config entry, identified by its serial number `psn`. Its devices are the stick, every inverter it lists, the battery of an inverter, the energy meter and the submeter.
- Only devices that actually exist get a device and entities. A battery, the meter and the submeter are added once their telemetry shows them, and a sensor once its device reports a value for it. Devices appear without a reload; a device that is no longer reported becomes unavailable and is only removed by the user.
- The integration is read-only. Do not add write or control features. The client sends `GET` requests to `getdev.cgi`, `getdevdata.cgi` and `wlanget.cgi` only.
- Treat `custom_components/solplanet_inverter/client.py` as the protocol boundary: all network I/O is asynchronous and happens there. Field names, scale factors and state codes live in `models.py` only. Entity properties are memory-only.
- Never invent field names, scale factors, state codes or device capabilities; they come from `docs/PROTOCOL.md`.
- Never read the stick's secrets (`key`, `pdk`, `ser`) or its cloud fields (`host`, `port`, `status`). Never log raw responses, credentials, serial numbers, network names or user-provided payloads.
- Energy entities need the correct device class, unit and state class. Confirm counter reset semantics from protocol evidence before changing them.
- Keep unique IDs stable: `<device identifier>_<description key>`, with the identifiers `<psn>`, `<inverter serial>`, `<inverter serial>_battery`, `<psn>_meter` and `<psn>_submeter`. There is no migration yet; once a release is in use, change identifiers or stored data only through an explicit, tested migration.
- Keep setup, reconfiguration, options, device discovery and device removal covered by tests, and coverage above 90%. Never lower the threshold.
- Keep `strings.json`, `translations/en.json` and every other file of `translations/` (`ar`, `da`, `de`, `es`, `fi`, `fr`, `hu`, `it`, `nb`, `nl`, `pl`, `sv`, `zh-Hans`, `zh-Hant`) structurally consistent; each is written entirely in its own language, never in English.
- Run `scripts/check` before submitting; Hassfest runs in CI.
