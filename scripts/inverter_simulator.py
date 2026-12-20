"""Simulate the read-only local JSON API of Solplanet inverters."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Self

from aiohttp import web
from aiohttp.typedefs import Handler

_INVERTER_DEVICE: Final = "2"


@dataclass(frozen=True)
class Inverter:
    """A simulated inverter: what its address answers about it, as the configuration gives it."""

    info: dict[str, Any]
    data: dict[str, Any]

    def __post_init__(self) -> None:
        """Reject an inverter without a serial number or with answers that are not JSON objects."""
        if not isinstance(self.info, dict) or not isinstance(self.data, dict):
            raise ValueError("Inverter info and data must be JSON objects")
        serial = self.info.get("isn")
        if not isinstance(serial, str) or not serial.strip():
            raise ValueError("Inverter info must have a non-empty isn")

    @property
    def serial(self) -> str:
        """Return the serial number of the inverter."""
        return str(self.info["isn"])


@dataclass(frozen=True)
class Simulation:
    """The inverters reported at the simulated address."""

    inverters: tuple[Inverter, ...] = ()

    @classmethod
    def from_json(cls, config: object) -> Self:
        """Build a simulation from the parsed JSON configuration, validating it."""
        if not isinstance(config, dict):
            raise ValueError("Configuration must be a JSON object")
        if unknown := config.keys() - {"inverters"}:
            raise ValueError(f"Unknown configuration fields: {', '.join(sorted(unknown))}")
        items = config.get("inverters", [])
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise ValueError("Inverters must be a list of JSON objects")
        inverters = tuple(Inverter(**item) for item in items)
        if len({inverter.serial for inverter in inverters}) != len(inverters):
            raise ValueError("Inverter serial numbers must be unique")
        return cls(inverters)

    def inverter(self, serial: str) -> Inverter | None:
        """Return the inverter with the serial number, if any."""
        return next((inverter for inverter in self.inverters if inverter.serial == serial), None)


class SimulationFile:
    """A simulation that follows the changes of its configuration file."""

    def __init__(self, path: Path) -> None:
        """Load the file; raise if it is missing or invalid."""
        self._path = path
        self._modified = self._stamp()
        self._simulation = self._read()

    def _stamp(self) -> tuple[int, int, int]:
        """Return what changes when the file is rewritten or replaced."""
        stat = self._path.stat()
        return stat.st_mtime_ns, stat.st_ino, stat.st_size

    def _read(self) -> Simulation:
        """Parse the configuration file."""
        return Simulation.from_json(json.loads(self._path.read_text(encoding="utf-8")))

    def __call__(self) -> Simulation:
        """Return the simulation; a file that became invalid keeps the last one."""
        try:
            modified = self._stamp()
            if modified != self._modified:
                self._simulation = self._read()
                self._modified = modified
        except (OSError, TypeError, ValueError) as err:
            print(f"Simulator configuration not reloaded: {err}", file=sys.stderr)
        return self._simulation


SIMULATION: Final[web.AppKey[Callable[[], Simulation]]] = web.AppKey("simulation")


def _require_inverter_device(request: web.Request) -> None:
    """Answer 400 unless the request asks about inverters, the only device simulated."""
    if request.query.get("device") != _INVERTER_DEVICE:
        raise web.HTTPBadRequest


async def get_device(request: web.Request) -> web.Response:
    """Answer ``getdev.cgi``: the info of every inverter at the address."""
    _require_inverter_device(request)
    inverters = request.app[SIMULATION]().inverters
    return web.json_response(
        {"num": len(inverters), "inv": [inverter.info for inverter in inverters]}
    )


async def get_device_data(request: web.Request) -> web.Response:
    """Answer ``getdevdata.cgi``: the data of the inverter the request names."""
    _require_inverter_device(request)
    inverter = request.app[SIMULATION]().inverter(request.query.get("sn", ""))
    if inverter is None:
        raise web.HTTPNotFound
    return web.json_response(inverter.data)


@web.middleware
async def print_request(request: web.Request, handler: Handler) -> web.StreamResponse:
    """Print the method and the endpoint, with its parameters, of every request."""
    print(f"{request.method} {request.path_qs}", file=sys.stderr, flush=True)
    return await handler(request)


def create_app(simulation: Callable[[], Simulation]) -> web.Application:
    """Return the web application that serves what ``simulation`` returns."""
    app = web.Application(middlewares=[print_request])
    app[SIMULATION] = simulation
    app.router.add_get("/getdev.cgi", get_device)
    app.router.add_get("/getdevdata.cgi", get_device_data)
    return app


def main() -> None:
    """Run the simulator until interrupted."""
    parser = argparse.ArgumentParser(
        description="Simulate the read-only local JSON API of Solplanet inverters."
    )
    parser.add_argument("--port", type=int, required=True, help="port to listen on")
    parser.add_argument("--config", type=Path, required=True, help="path to the JSON file")
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    try:
        simulation = SimulationFile(args.config)
    except (OSError, TypeError, ValueError) as err:
        parser.exit(1, f"Invalid simulator configuration: {err}\n")
    web.run_app(create_app(simulation), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
