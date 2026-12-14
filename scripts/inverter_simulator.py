"""Simulate the read-only local JSON API of a Solplanet Wi-Fi stick."""

from __future__ import annotations

import argparse
import datetime
import json
import ssl
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Final, Self

from aiohttp import web

_CONFIG_FIELDS: Final = frozenset({"dongle", "inverters", "meter", "submeter"})


class _Device(StrEnum):
    """The value of the ``device`` query parameter for each kind of device."""

    INVERTER = "2"
    METER = "3"
    BATTERY = "4"


def _require_text(owner: str, **values: object) -> None:
    """Raise unless every given value is a non-empty text."""
    for name, value in values.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{owner} {name} must be a non-empty string")


def _require_flag(owner: str, **values: object) -> None:
    """Raise unless every given value is a boolean."""
    for name, value in values.items():
        if not isinstance(value, bool):
            raise ValueError(f"{owner} {name} must be true or false")


@dataclass(frozen=True)
class Wifi:
    """The wireless network of the simulated stick."""

    ssid: str = "Simulated network"
    signal: int = -62

    def __post_init__(self) -> None:
        """Reject a network without a name or with an impossible signal strength."""
        _require_text("Wifi", ssid=self.ssid)
        if isinstance(self.signal, bool) or not isinstance(self.signal, int) or self.signal >= 0:
            raise ValueError("Wifi signal must be a negative integer")


@dataclass(frozen=True)
class Dongle:
    """The simulated Wi-Fi stick. Without ``wifi`` it is a wired stick."""

    serial: str = "SIM-STICK-001"
    name: str = "Wi-Fi Stick"
    model: str = "SIM-STICK"
    wifi: Wifi | None = field(default_factory=Wifi)

    def __post_init__(self) -> None:
        """Reject a stick without a usable serial number, name and model."""
        _require_text("Dongle", serial=self.serial, name=self.name, model=self.model)

    @classmethod
    def from_json(cls, config: object) -> Self:
        """Build the stick from its part of the configuration."""
        if not isinstance(config, dict):
            raise ValueError("Dongle must be a JSON object")
        if "wifi" not in config:
            return cls(**config)
        wifi = config["wifi"]
        if wifi is not None and not isinstance(wifi, dict):
            raise ValueError("Dongle wifi must be a JSON object or null")
        return cls(**config | {"wifi": None if wifi is None else Wifi(**wifi)})


@dataclass(frozen=True)
class Inverter:
    """A simulated inverter, identified by its serial number."""

    serial: str
    model: str
    battery: bool = False
    sleeping: bool = False

    def __post_init__(self) -> None:
        """Reject inverters without a usable serial number and model."""
        _require_text("Inverter", serial=self.serial, model=self.model)
        _require_flag("Inverter", battery=self.battery, sleeping=self.sleeping)


@dataclass(frozen=True)
class Simulation:
    """The stick served at the simulated address and the devices behind it."""

    dongle: Dongle = field(default_factory=Dongle)
    inverters: tuple[Inverter, ...] = ()
    meter: bool = False
    submeter: bool = False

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
        meter, submeter = config.get("meter", False), config.get("submeter", False)
        _require_flag("Simulation", meter=meter, submeter=submeter)
        if submeter and not meter:
            raise ValueError("A submeter needs a meter")
        return cls(Dongle.from_json(config.get("dongle", {})), inverters, meter, submeter)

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


def _dongle(dongle: Dongle) -> dict[str, Any]:
    """Return the identity of the stick, with made-up values for its secrets."""
    return {
        "psn": dongle.serial,
        "key": "SIMULATED-KEY",
        "typ": 5,
        "nam": dongle.name,
        "mod": dongle.model,
        "muf": "Simulator",
        "brd": "Simulator",
        "hw": "SIM-HW-1",
        "sw": "SIM-SW-1.0",
        "wsw": "SIM-WSW",
        "tim": "2026-01-01 12:00:00",
        "pdk": "SIMULATED-PDK",
        "ser": "SIMULATED-SER",
        "protocol": "V2.0",
        "host": "simulated.invalid",
        "port": 1883,
        "status": 0,
    }


def _wlan(wifi: Wifi) -> dict[str, Any]:
    """Return the payload of the wireless network of the stick."""
    return {
        "mode": "STATION",
        "sid": wifi.ssid,
        "srh": wifi.signal,
        "ip": "192.0.2.10",
        "gtw": "192.0.2.1",
        "msk": "255.255.255.0",
    }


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


def _inverter_telemetry(position: int) -> dict[str, Any]:
    """Return the telemetry payload of a producing inverter."""
    return {
        "flg": 1,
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
        "err": 0,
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


def _meter_identity(simulation: Simulation) -> dict[str, Any]:
    """Return the identity payload of the meter and the submeter."""
    if not simulation.meter:
        return {"mod": 0, "enb": 0, "sec_enb": 0}
    identity: dict[str, Any] = {
        "mod": 1,
        "enb": 1,
        "sn": "SIM-METER-001",
        "manufactory": "Simulator",
        "name": "SIM-METER",
        "sec_enb": int(simulation.submeter),
    }
    if simulation.submeter:
        identity |= {
            "sec_sn": "SIM-METER-002",
            "sec_manufactory": "Simulator",
            "sec_name": "SIM-SUBMETER",
        }
    return identity


def _meter_telemetry(present: bool, *, submeter: bool = False) -> dict[str, Any]:
    """Return the telemetry of a meter; one that is not installed only reads zeros."""
    if not present:
        return {"flg": 0, "pac": 0, "itd": 0, "otd": 0, "iet": 0, "oet": 0}
    if submeter:
        return {"flg": 1, "pac": 350, "itd": 120, "otd": 0, "iet": 2310, "oet": 0}
    return {"flg": 1, "pac": -128, "itd": 284, "otd": 512, "iet": 4520, "oet": 6000}


def _battery_identity(inverter: Inverter) -> dict[str, Any]:
    """Return the identity payload of the battery of an inverter."""
    if not inverter.battery:
        return {"type": 0, "mod_r": 0}
    return {
        "type": 1,
        "mod_r": 2,
        "isn": f"{inverter.serial}-BAT",
        "charge_max": 100,
        "discharge_max": 10,
        "battery": {
            "manufactoty": "Simulator",
            "partno": "SIM-BATTERY",
            "softwarever": "SIM-BMS-1.0",
            "hardwarever": "SIM-BMS-HW-1",
        },
    }


def _battery_telemetry(inverter: Inverter) -> dict[str, Any]:
    """Return the telemetry of a battery; without a battery it only reads zeros."""
    if not inverter.battery:
        return {"flg": 0, "cst": 0, "bst": 0, "vb": 0, "cb": 0, "pb": 0, "tb": 0, "soc": 0}
    return {
        "flg": 1,
        "ppv": 2400,
        "etdpv": 51,
        "etopv": 8400,
        "cst": 10,
        "bst": 2,
        "vb": 5120,
        "cb": 48,
        "pb": 246,
        "tb": 221,
        "soc": 64,
        "soh": 98,
        "cli": 500,
        "clo": 500,
        "ebi": 3200,
        "ebo": 2900,
        "eaci": 120,
        "eaco": 3100,
        "vesp": 2300,
        "cesp": 12,
        "fesp": 5000,
        "pesp": 276,
        "rpesp": 10,
        "etdesp": 4,
        "etoesp": 96,
        "charge_ac_td": 0,
        "charge_ac_to": 120,
        "vl1esp": 2300,
        "il1esp": 12,
        "pac1esp": 276,
        "qac1esp": 10,
    }


def _inverter(request: web.Request) -> tuple[int, Inverter]:
    """Return the inverter a request names and its position; answer 404 if there is none."""
    simulation = request.app[SIMULATION]()
    position = simulation.position(request.query.get("sn", ""))
    if position is None:
        raise web.HTTPNotFound
    return position, simulation.inverters[position]


async def get_device(request: web.Request) -> web.Response:
    """Answer ``getdev.cgi``: the identity of the stick or of its devices."""
    simulation = request.app[SIMULATION]()
    match request.query.get("device"):
        case None:
            return web.json_response(_dongle(simulation.dongle))
        case _Device.INVERTER:
            return web.json_response(_inverters(simulation))
        case _Device.METER:
            return web.json_response(_meter_identity(simulation))
        case _Device.BATTERY:
            return web.json_response(_battery_identity(_inverter(request)[1]))
    raise web.HTTPBadRequest


async def get_device_data(request: web.Request) -> web.Response:
    """Answer ``getdevdata.cgi``: the telemetry of a device."""
    simulation = request.app[SIMULATION]()
    match request.query.get("device"):
        case _Device.INVERTER:
            position, inverter = _inverter(request)
            if inverter.sleeping:
                return web.json_response(_sleeping_inverter_telemetry())
            return web.json_response(_inverter_telemetry(position))
        case _Device.METER if "submeter" in request.query:
            return web.json_response(_meter_telemetry(simulation.submeter, submeter=True))
        case _Device.METER:
            return web.json_response(_meter_telemetry(simulation.meter))
        case _Device.BATTERY:
            return web.json_response(_battery_telemetry(_inverter(request)[1]))
    raise web.HTTPBadRequest


async def get_wlan(request: web.Request) -> web.Response:
    """Answer ``wlanget.cgi``: the wireless network of the stick."""
    wifi = request.app[SIMULATION]().dongle.wifi
    if request.query.get("info") != "2":
        raise web.HTTPBadRequest
    if wifi is None:
        raise web.HTTPNotFound
    return web.json_response(_wlan(wifi))


def create_app(simulation: Callable[[], Simulation]) -> web.Application:
    """Return the web application that serves what ``simulation`` returns."""
    app = web.Application()
    app[SIMULATION] = simulation
    app.router.add_get("/getdev.cgi", get_device)
    app.router.add_get("/getdevdata.cgi", get_device_data)
    app.router.add_get("/wlanget.cgi", get_wlan)
    return app


def self_signed_certificate(directory: Path) -> tuple[Path, Path]:
    """Write a self-signed certificate and its key and return their paths."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Solplanet simulator")])
    now = datetime.datetime.now(datetime.UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=365))
        .sign(key, hashes.SHA256())
    )
    cert_path, key_path = directory / "simulator.crt", directory / "simulator.key"
    cert_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return cert_path, key_path


def tls_context(cert: Path | None, key: Path | None) -> ssl.SSLContext:
    """Return a server context for the certificate, or for a new self-signed one."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    if cert is not None and key is not None:
        context.load_cert_chain(cert, key)
        return context
    with tempfile.TemporaryDirectory() as directory:
        context.load_cert_chain(*self_signed_certificate(Path(directory)))
    return context


def main() -> None:
    """Run the simulator until interrupted."""
    parser = argparse.ArgumentParser(
        description="Simulate the read-only local JSON API of a Solplanet Wi-Fi stick."
    )
    parser.add_argument("--port", type=int, required=True, help="port to listen on")
    parser.add_argument("--config", type=Path, required=True, help="path to the JSON file")
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on")
    parser.add_argument("--https", action="store_true", help="serve HTTPS instead of HTTP")
    parser.add_argument("--cert", type=Path, help="certificate for --https (PEM)")
    parser.add_argument("--key", type=Path, help="private key for --https (PEM)")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if (args.cert is None) != (args.key is None):
        parser.error("--cert and --key must be given together")
    if args.cert is not None and not args.https:
        parser.error("--cert and --key need --https")
    try:
        simulation = SimulationFile(args.config)
    except (OSError, TypeError, ValueError) as err:
        parser.exit(1, f"Invalid simulator configuration: {err}\n")
    context = None
    if args.https:
        try:
            context = tls_context(args.cert, args.key)
        except (OSError, ssl.SSLError) as err:
            parser.exit(1, f"Invalid certificate or key: {err}\n")
    web.run_app(create_app(simulation), host=args.host, port=args.port, ssl_context=context)


if __name__ == "__main__":
    main()
