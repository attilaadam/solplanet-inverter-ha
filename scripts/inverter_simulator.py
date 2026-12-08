"""Simulate the read-only local JSON API of a Solplanet inverter.

One process simulates one address, whose inverters come from a JSON file:

    python scripts/inverter_simulator.py --port 8484 \\
        --config scripts/inverter_simulator.example.json

The integration supports exactly one inverter per address. A file with no
inverter or with several simulates the addresses it refuses.

The telemetry is synthetic. It exercises the integration's code paths and says
nothing about what a real firmware returns.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Self

from aiohttp import web

_CONFIG_FIELDS: Final = frozenset({"inverters"})


@dataclass(frozen=True)
class Inverter:
    """A simulated inverter, identified by its serial number."""

    serial: str
    model: str

    def __post_init__(self) -> None:
        """Reject inverters without a usable serial number and model."""
        if not all(isinstance(value, str) and value.strip() for value in (self.serial, self.model)):
            raise ValueError("Inverter serial and model must be non-empty strings")


@dataclass(frozen=True)
class Simulation:
    """The inverters served at the simulated address."""

    inverters: tuple[Inverter, ...] = ()

    @classmethod
    def from_json(cls, config: object) -> Self:
        """Build a simulation from the parsed JSON configuration, validating it."""
        if not isinstance(config, dict):
            raise ValueError("Configuration must be a JSON object")
        if unknown := config.keys() - _CONFIG_FIELDS:
            raise ValueError(f"Unknown configuration fields: {', '.join(sorted(unknown))}")
        items = config.get("inverters", [])
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise ValueError("Inverters must be a list of JSON objects")
        inverters = tuple(Inverter(**item) for item in items)
        if len({inverter.serial for inverter in inverters}) != len(inverters):
            raise ValueError("Inverter serial numbers must be unique")
        return cls(inverters)

    def position(self, serial: str) -> int | None:
        """Return the index of the inverter with the serial number, if any."""
        serials = [inverter.serial for inverter in self.inverters]
        return serials.index(serial) if serial in serials else None


SIMULATION: Final = web.AppKey("simulation", Simulation)

_DEVICE_INVERTER: Final = "2"


def _identity(simulation: Simulation) -> dict[str, Any]:
    inverters = [
        {"isn": inverter.serial, "model": inverter.model, "mty": 12, "msw": "mock-1.0"}
        for inverter in simulation.inverters
    ]
    return {"num": len(inverters), "inv": inverters}


def _telemetry(position: int) -> dict[str, Any]:
    return {
        "flg": 1,
        "tmp": 315,
        "fac": 5000,
        "pac": 2040 + position * 200,
        "eto": 12560 + position * 500,
        "etd": 243,
        "hto": 1200,
        "pf": 100,
        "vac": [2301, 2298, 2304],
        "iac": [27, 26, 28],
        "vpv": [3650, 3720],
        "ipv": [52, 48],
    }


async def get_device(request: web.Request) -> web.Response:
    """Answer ``getdev.cgi``: the identity of the inverters."""
    if request.query.get("device") != _DEVICE_INVERTER:
        raise web.HTTPBadRequest
    return web.json_response(_identity(request.app[SIMULATION]))


async def get_device_data(request: web.Request) -> web.Response:
    """Answer ``getdevdata.cgi``: the telemetry of an inverter."""
    if request.query.get("device") != _DEVICE_INVERTER:
        raise web.HTTPBadRequest
    position = request.app[SIMULATION].position(request.query.get("sn", ""))
    if position is None:
        raise web.HTTPNotFound
    return web.json_response(_telemetry(position))


def create_app(simulation: Simulation) -> web.Application:
    """Return the web application that serves the simulation."""
    app = web.Application()
    app[SIMULATION] = simulation
    app.router.add_get("/getdev.cgi", get_device)
    app.router.add_get("/getdevdata.cgi", get_device_data)
    return app


def main() -> None:
    """Run the simulator until interrupted."""
    parser = argparse.ArgumentParser(
        description="Simulate the read-only local JSON API of a Solplanet inverter."
    )
    parser.add_argument("--port", type=int, required=True, help="port to listen on")
    parser.add_argument("--config", type=Path, required=True, help="path to the JSON file")
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    try:
        simulation = Simulation.from_json(json.loads(args.config.read_text(encoding="utf-8")))
    except (OSError, TypeError, ValueError) as err:
        parser.exit(1, f"Invalid simulator configuration: {err}\n")
    web.run_app(create_app(simulation), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
