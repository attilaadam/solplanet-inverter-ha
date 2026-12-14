# Contributing

Thank you for helping. [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) explains the environment, the architecture and the checks.

1. Open an issue first for protocol questions and for changes in behavior.
2. Back every change to parsing or scaling with a sanitized capture, described in `docs/PROTOCOL.md`, and with tests. Test coverage stays above 90%.
3. Keep the scope: one Wi-Fi stick per config entry, with the stick, its inverters, their batteries, the energy meter and the submeter as devices, and only devices that actually exist. Keep the integration read-only. Control features need protocol documentation, a confirmation flow, safety limits and tests against real hardware before any code.
4. Change UI strings in `strings.json` and in every file of `translations/`, each in its own language.
5. Run `scripts/check` before opening a pull request, and `scripts/check --e2e` when a flow or the frontend is affected.
6. Write commit messages as [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, …). [Commitizen](https://commitizen-tools.github.io/commitizen/) is installed with the development tools and helps with it:
   - `cz commit` asks for the type, the scope and the description and writes the message.
   - `cz check --message "<message>"` tells whether a message is valid.
   - `pre-commit install --hook-type commit-msg` makes git refuse a commit whose message is not.
   - `cz bump` derives the next version from the commits since the last tag, writes it to `pyproject.toml` and `manifest.json`, updates `CHANGELOG.md` and creates the tag `v<version>`.

Never submit credentials, public IP addresses, serial numbers, raw diagnostics or unredacted captures.
