# Security policy

## Reporting a vulnerability

Report vulnerabilities privately through **Security → Report a vulnerability** on the GitHub repository. Do not open a public issue, and do not include credentials, serial numbers, public IP addresses, raw responses of the stick or site-specific diagnostics.

## What to know when using the integration

The local interface of the Wi-Fi stick is unauthenticated plain HTTP. Anyone on the same network can read it, and a device answering at the configured address is trusted. Keep the stick on a trusted LAN or VLAN, limit access to Home Assistant where you can, and never expose its port to the internet.

The integration only sends `GET` requests, to the read requests listed in [docs/PROTOCOL.md](docs/PROTOCOL.md). It never reads the secrets the stick reports about itself (`key`, `pdk`, `ser`), it does not log responses, and its diagnostics contain no telemetry, serial numbers, addresses or network names.
