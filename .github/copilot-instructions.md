# AI coding agent instructions

The full instructions are in [AGENTS.md](../AGENTS.md); the architecture is in [docs/DEVELOPMENT.md](../docs/DEVELOPMENT.md). In short:

- The integration is of type `device`: one inverter per config entry, identified by its serial number `isn`, and the inverter is the only device of the entry. A sensor is added once a value is reported for it.
- Setup refuses an address that reports no inverter and asks which one to add when it reports several. Reconfiguration only accepts an address that reports the same inverter. "No inverter listed" and "other inverters listed" are different errors. The inverter list is only requested then; the model is saved with the entry, and a poll only requests the telemetry.
- The integration is read-only. Do not add write or control features. The client sends `GET` requests to `getdev.cgi?device=2` and `getdevdata.cgi?device=2` only, over HTTP.
- Treat `custom_components/solplanet_inverter/client.py` as the protocol boundary: all network I/O is asynchronous and happens there. Field names, scale factors and state codes live in `models.py` only. Entity properties are memory-only.
- Never invent field names, scale factors, state codes or device capabilities; they come from `docs/PROTOCOL.md`.
- Never log raw responses, serial numbers, addresses or user-provided payloads. Test payloads are synthetic.
- Energy entities need the correct device class, unit and state class. Confirm counter reset semantics from protocol evidence before changing them.
- Keep unique IDs stable: `<inverter serial>_<description key>`.
- Keep setup, the choice of an inverter, reconfiguration and options covered by tests, and coverage above 90%. Never lower the threshold.
- Keep `strings.json`, `translations/en.json` and every other file of `translations/` (`ar`, `da`, `de`, `es`, `fi`, `fr`, `hu`, `it`, `nb`, `nl`, `pl`, `sv`, `zh-Hans`, `zh-Hant`) structurally consistent; each is written entirely in its own language, never in English.
- Run `scripts/check` before submitting; Hassfest runs in CI.
