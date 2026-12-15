# AI coding agent instructions

The full instructions are in [AGENTS.md](../AGENTS.md); the architecture is in [docs/DEVELOPMENT.md](../docs/DEVELOPMENT.md). In short:

- The integration is of type `device`: one inverter per config entry, identified by its serial number `isn`, and the inverter is the only device of the entry. The Wi-Fi stick (data logger) is how it is reached; what the stick reports about itself is shown as diagnostic sensors of the inverter.
- Setup refuses a stick that lists no inverter and asks which one to add when it lists several. Reconfiguration only accepts an address whose stick lists the same inverter. A poll fails while the stick does not list it. "No inverter listed" and "other inverters listed" are different errors.
- Batteries, energy meters, submeters, HTTPS and other ports than the stick's are not supported. A sensor is added once a value is reported for it.
- The integration is read-only. Do not add write or control features. The client sends `GET` requests to `getdev.cgi`, `getdevdata.cgi` and `wlanget.cgi` only, over HTTP.
- Treat `custom_components/solplanet_inverter/client.py` as the protocol boundary: all network I/O is asynchronous and happens there. Field names, scale factors and state codes live in `models.py` only. Entity properties are memory-only.
- Never invent field names, scale factors, state codes or device capabilities; they come from `docs/PROTOCOL.md`.
- Never read the stick's secrets (`key`, `pdk`, `ser`) or its cloud fields (`host`, `port`, `status`). Never log raw responses, credentials, serial numbers, network names or user-provided payloads.
- Energy entities need the correct device class, unit and state class. Confirm counter reset semantics from protocol evidence before changing them.
- Keep unique IDs stable: `<inverter serial>_<description key>`. There is no migration yet; once a release is in use, change identifiers or stored data only through an explicit, tested migration.
- Keep setup, the choice of an inverter, reconfiguration and options covered by tests, and coverage above 90%. Never lower the threshold.
- Keep `strings.json`, `translations/en.json` and every other file of `translations/` (`ar`, `da`, `de`, `es`, `fi`, `fr`, `hu`, `it`, `nb`, `nl`, `pl`, `sv`, `zh-Hans`, `zh-Hant`) structurally consistent; each is written entirely in its own language, never in English.
- Run `scripts/check` before submitting; Hassfest runs in CI.
