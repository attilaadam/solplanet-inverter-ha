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

_INVERTER_DEVICE: Final = "2"


def _require_text(owner: str, **values: object) -> None:
    """Raise unless every given value is a non-empty text."""
    for name, value in values.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{owner} {name} must be a non-empty string")


@dataclass(frozen=True)
class Inverter:
    """A simulated inverter, identified by its serial number."""

    serial: str
    model: str
    sleeping: bool = False
    error: int = 0

    def __post_init__(self) -> None:
        """Reject inverters without a usable serial number, model and error code."""
        _require_text("Inverter", serial=self.serial, model=self.model)
        if not isinstance(self.sleeping, bool):
            raise ValueError("Inverter sleeping must be true or false")
        if isinstance(self.error, bool) or not isinstance(self.error, int) or self.error < 0:
            raise ValueError("Inverter error must be a non-negative integer")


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

    def position(self, serial: str) -> int | None:
        """Return the index of the inverter with the serial number, if any."""
        serials = [inverter.serial for inverter in self.inverters]
        return serials.index(serial) if serial in serials else None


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
                print("Simulator configuration reloaded.", file=sys.stderr)
        except (OSError, TypeError, ValueError) as err:
            print(f"Simulator configuration not reloaded: {err}", file=sys.stderr)
        return self._simulation


SIMULATION: Final[web.AppKey[Callable[[], Simulation]]] = web.AppKey("simulation")


def _inverters(simulation: Simulation) -> dict[str, Any]:
    """Return the payload that lists the inverters."""
    inverters = [
        {
            "isn": inverter.serial,
            "model": inverter.model,
            "mty": 12,
            "msw": "SIM-MASTER-1.0 ",
            "ssw": "SIM-SLAVE-2.0 ",
            "tsw": "SIM-SECURITY-3.0 ",
        }
        for inverter in simulation.inverters
    ]
    return {"num": len(inverters), "inv": inverters}


def _inverter_telemetry(position: int, error: int) -> dict[str, Any]:
    """Return the telemetry payload of a producing inverter, which is at fault with an error."""
    return {
        "flg": 2 if error else 1,
        "tim": "20260101120000",
        "tmp": 315,
        "fac": 5000,
        "pac": 2040 + position * 200,
        "sac": 2050,
        "qac": 120,
        "eto": 12560 + position * 500,
        "etd": 243,
        "hto": 1200,
        "pf": 99,
        "wan": 0,
        "err": error,
        "vac": [2301, 2298, 2304],
        "iac": [27, 26, 28],
        "vpv": [3650, 3720],
        "ipv": [52, 48],
        "pac1": 680,
        "qac1": 40,
        "pac2": 680,
        "qac2": 40,
        "pac3": 680,
        "qac3": 40,
    }


def _sleeping_inverter_telemetry() -> dict[str, Any]:
    """Return the telemetry payload of a sleeping inverter: only not-reported values."""
    return {
        "flg": 255,
        "tim": "19700101000012",
        "tmp": -32768,
        "fac": 65535,
        "pac": 4294967295,
        "sac": 4294967295,
        "qac": 2147483648,
        "eto": 4294967295,
        "etd": 4294967295,
        "hto": 4294967295,
        "pf": 0,
        "wan": 0,
        "err": 0,
        "vac": [],
        "iac": [],
        "vpv": [],
        "ipv": [],
    }


def _require_inverter_device(request: web.Request) -> None:
    """Answer 400 unless the request asks about inverters, the only device simulated."""
    if request.query.get("device") != _INVERTER_DEVICE:
        raise web.HTTPBadRequest


def _inverter(request: web.Request) -> tuple[int, Inverter]:
    """Return the inverter a request names and its position; answer 404 if there is none."""
    simulation = request.app[SIMULATION]()
    position = simulation.position(request.query.get("sn", ""))
    if position is None:
        raise web.HTTPNotFound
    return position, simulation.inverters[position]


async def get_device(request: web.Request) -> web.Response:
    """Answer ``getdev.cgi``: the identity of the inverters at the address."""
    _require_inverter_device(request)
    return web.json_response(_inverters(request.app[SIMULATION]()))


async def get_device_data(request: web.Request) -> web.Response:
    """Answer ``getdevdata.cgi``: the telemetry of an inverter."""
    _require_inverter_device(request)
    position, inverter = _inverter(request)
    if inverter.sleeping:
        return web.json_response(_sleeping_inverter_telemetry())
    return web.json_response(_inverter_telemetry(position, inverter.error))


def create_app(simulation: Callable[[], Simulation]) -> web.Application:
    """Return the web application that serves what ``simulation`` returns."""
    app = web.Application()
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
