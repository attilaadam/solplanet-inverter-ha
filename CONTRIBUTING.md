# Contributing

Thank you for helping. [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) explains the environment, the architecture and the checks.

1. Open an issue first for protocol questions and for changes in behavior.
2. Back every change to parsing or scaling with a sanitized capture, described in `docs/PROTOCOL.md`, and with tests. Test coverage stays at 100%.
3. Keep the scope: one inverter per config entry, as a single device. No batteries, meters, submeters, datalogger device or several inverters at one address. Keep the integration read-only. Control features need protocol documentation, a confirmation flow, safety limits and tests against real hardware before any code.
4. Change UI strings in `strings.json` and in `translations/en.json` and `translations/hu.json`.
5. Run `scripts/check` before opening a pull request, and `scripts/check --e2e` when a flow or the frontend is affected.
6. Write commit messages as [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, …).

Never submit credentials, public IP addresses, serial numbers, raw diagnostics or unredacted captures.
