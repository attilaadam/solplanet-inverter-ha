# Claude / AI coding agent guidance

Read `AGENTS.md` and `.github/copilot-instructions.md` before changing code. The integration is of type `device`: a config entry is one inverter, identified by its serial number, and the inverter is its only device; the Wi-Fi stick that serves it is shown as diagnostic sensors of the inverter. Batteries, energy meters, submeters and HTTPS are not supported. Preserve the read-only safety boundary until a control feature has protocol documentation, a confirmation flow, safety limits, and hardware-backed tests. Never read the stick's secrets (`key`, `pdk`, `ser`). Never invent register addresses, scaling factors, state codes, history parameters, or device capabilities.

@AGENTS.md
