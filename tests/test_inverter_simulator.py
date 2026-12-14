"""Tests for the Wi-Fi stick simulator used for manual and end-to-end testing."""

from __future__ import annotations

import json
import os
import socket
import ssl
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any
from urllib.error import URLError

import pytest
from aiohttp.test_utils import TestClient, TestServer

from scripts.inverter_simulator import (
    Dongle,
    Inverter,
    Simulation,
    SimulationFile,
    Wifi,
    create_app,
    tls_context,
)

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
SIMULATOR = SCRIPTS / "inverter_simulator.py"
CONFIG = {
    "dongle": {"serial": "STICK", "name": "Stick", "model": "Model"},
    "inverters": [
        {"serial": "INV", "model": "Inverter"},
        {"serial": "HYBRID", "model": "Hybrid inverter", "battery": True},
        {"serial": "ASLEEP", "model": "Sleeping inverter", "sleeping": True},
    ],
    "meter": True,
    "submeter": True,
}
SERVE = ("--port", "8485", "--config", "{config}")
BARE_CONFIG = {
    "dongle": {"wifi": None},
    "inverters": [{"serial": "INV", "model": "Inverter"}],
}


def test_simulation_from_json() -> None:
    simulation = Simulation.from_json(CONFIG)

    assert simulation.dongle == Dongle(serial="STICK", name="Stick", model="Model", wifi=Wifi())
    assert simulation.inverters == (
        Inverter("INV", "Inverter"),
        Inverter("HYBRID", "Hybrid inverter", battery=True),
        Inverter("ASLEEP", "Sleeping inverter", sleeping=True),
    )
    assert (simulation.meter, simulation.submeter) == (True, True)
    assert simulation.position("HYBRID") == 1
    assert simulation.position("OTHER") is None


def test_empty_simulation_is_a_stick_without_devices() -> None:
    simulation = Simulation.from_json({})

    assert simulation == Simulation()
    assert simulation.dongle.serial
    assert simulation.dongle.wifi == Wifi()
    assert not simulation.inverters
    assert (simulation.meter, simulation.submeter) == (False, False)


def test_dongle_wifi() -> None:
    wired = Simulation.from_json({"dongle": {"wifi": None}})
    wireless = Simulation.from_json({"dongle": {"wifi": {"ssid": "Network", "signal": -40}}})

    assert wired.dongle.wifi is None
    assert wireless.dongle.wifi == Wifi(ssid="Network", signal=-40)


@pytest.mark.parametrize(
    ("config", "error"),
    [
        ([], "JSON object"),
        ({"batteries": {}}, "Unknown configuration fields: batteries"),
        ({"dongle": []}, "Dongle must be a JSON object"),
        ({"dongle": {"serial": " "}}, "Dongle serial must be a non-empty string"),
        ({"dongle": {"name": 5}}, "Dongle name must be a non-empty string"),
        ({"dongle": {"wifi": "Network"}}, "Dongle wifi must be a JSON object or null"),
        ({"dongle": {"wifi": {"ssid": ""}}}, "Wifi ssid must be a non-empty string"),
        ({"dongle": {"wifi": {"signal": 0}}}, "Wifi signal must be a negative integer"),
        ({"dongle": {"wifi": {"signal": True}}}, "Wifi signal must be a negative integer"),
        ({"dongle": {"wifi": {"signal": "-60"}}}, "Wifi signal must be a negative integer"),
        ({"inverters": {}}, "list of JSON objects"),
        ({"inverters": ["INV"]}, "list of JSON objects"),
        ({"inverters": [{"serial": "A", "model": " "}]}, "Inverter model must be a non-empty"),
        ({"inverters": [{"serial": 5, "model": "Inverter"}]}, "Inverter serial must be a non-"),
        (
            {"inverters": [{"serial": "A", "model": "One", "battery": "yes"}]},
            "Inverter battery must be true or false",
        ),
        (
            {"inverters": [{"serial": "A", "model": "One", "sleeping": 1}]},
            "Inverter sleeping must be true or false",
        ),
        (
            {"inverters": [{"serial": "A", "model": "One"}, {"serial": "A", "model": "Two"}]},
            "serial numbers must be unique",
        ),
        ({"meter": "yes"}, "Simulation meter must be true or false"),
        ({"meter": True, "submeter": 1}, "Simulation submeter must be true or false"),
        ({"submeter": True}, "A submeter needs a meter"),
    ],
)
def test_invalid_configuration(config: object, error: str) -> None:
    with pytest.raises(ValueError, match=error):
        Simulation.from_json(config)


@pytest.mark.parametrize(
    "config",
    [
        {"dongle": {"colour": "red"}},
        {"dongle": {"wifi": {"password": "x"}}},
        {"inverters": [{"serial": "A"}]},
        {"inverters": [{"serial": "A", "model": "One", "phases": 3}]},
    ],
)
def test_unknown_and_missing_device_fields_are_rejected(config: object) -> None:
    with pytest.raises(TypeError):
        Simulation.from_json(config)


def test_example_configuration_is_valid() -> None:
    config = json.loads((SCRIPTS / "inverter_simulator.example.json").read_text(encoding="utf-8"))

    simulation = Simulation.from_json(config)

    assert len(simulation.inverters) > 1
    assert any(inverter.battery for inverter in simulation.inverters)
    assert simulation.meter


def _write(path: Path, config: object, *, modified: int) -> None:
    """Write the configuration with a modification time that differs for sure."""
    path.write_text(json.dumps(config), encoding="utf-8")
    seconds = 1_700_000_000 + modified
    os.utime(path, (seconds, seconds))


def test_simulation_file_follows_the_changes_of_its_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "simulation.json"
    _write(path, {}, modified=0)
    simulation = SimulationFile(path)
    assert not simulation().inverters

    _write(path, BARE_CONFIG, modified=1)
    assert [inverter.serial for inverter in simulation().inverters] == ["INV"]
    assert "reloaded" in capsys.readouterr().err

    assert simulation() is simulation()
    assert not capsys.readouterr().err


@pytest.mark.parametrize("content", ["not json", '{"submeter": true}', '{"inverters": [{}]}'])
def test_simulation_file_keeps_the_last_valid_configuration(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: str
) -> None:
    path = tmp_path / "simulation.json"
    _write(path, BARE_CONFIG, modified=0)
    simulation = SimulationFile(path)

    path.write_text(content, encoding="utf-8")
    assert [inverter.serial for inverter in simulation().inverters] == ["INV"]
    assert "not reloaded" in capsys.readouterr().err

    path.unlink()
    assert [inverter.serial for inverter in simulation().inverters] == ["INV"]
    assert "not reloaded" in capsys.readouterr().err

    _write(path, {}, modified=2)
    assert not simulation().inverters


@pytest.mark.parametrize("content", [None, "not json", '{"meter": 1}', '{"dongle": {"x": 1}}'])
def test_simulation_file_must_be_valid_at_start(tmp_path: Path, content: str | None) -> None:
    path = tmp_path / "simulation.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")

    with pytest.raises((OSError, TypeError, ValueError)):
        SimulationFile(path)


async def _get(config: dict[str, Any], path: str) -> tuple[int, Any]:
    """Fetch one endpoint and return its JSON object."""
    simulation = Simulation.from_json(config)
    async with TestClient(TestServer(create_app(lambda: simulation))) as client:
        response = await client.get(path)
        return response.status, await response.json() if response.status == 200 else None


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/getdev.cgi", {"psn": "STICK", "nam": "Stick", "mod": "Model", "protocol": "V2.0"}),
        ("/wlanget.cgi?info=2", {"mode": "STATION", "sid": "Simulated network", "srh": -62}),
        ("/getdev.cgi?device=2", {"num": 3}),
        ("/getdevdata.cgi?device=2&sn=INV", {"flg": 1, "pac": 2040, "eto": 12560}),
        ("/getdevdata.cgi?device=2&sn=HYBRID", {"flg": 1, "pac": 2240, "eto": 13060}),
        ("/getdevdata.cgi?device=2&sn=ASLEEP", {"flg": 255, "pac": 4294967295, "vpv": []}),
        ("/getdev.cgi?device=4&sn=HYBRID", {"type": 1, "mod_r": 2, "isn": "HYBRID-BAT"}),
        ("/getdevdata.cgi?device=4&sn=HYBRID", {"soc": 64, "vb": 5120, "bst": 2}),
        ("/getdev.cgi?device=4&sn=INV", {"type": 0, "mod_r": 0}),
        ("/getdevdata.cgi?device=4&sn=INV", {"soc": 0, "vb": 0, "pb": 0}),
        ("/getdev.cgi?device=3", {"sn": "SIM-METER-001", "sec_enb": 1, "sec_sn": "SIM-METER-002"}),
        ("/getdevdata.cgi?device=3", {"pac": -128, "iet": 4520, "oet": 6000}),
        ("/getdevdata.cgi?device=3&submeter=1", {"pac": 350, "iet": 2310, "oet": 0}),
    ],
)
@pytest.mark.usefixtures("socket_enabled")
async def test_endpoints(path: str, expected: dict[str, Any]) -> None:
    status, payload = await _get(CONFIG, path)

    assert status == 200
    assert expected.items() <= payload.items()


@pytest.mark.usefixtures("socket_enabled")
async def test_inverters_are_listed_with_their_three_firmware_versions() -> None:
    _, payload = await _get(CONFIG, "/getdev.cgi?device=2")

    assert [item["isn"] for item in payload["inv"]] == ["INV", "HYBRID", "ASLEEP"]
    assert all({"model", "msw", "ssw", "tsw"} <= item.keys() for item in payload["inv"])


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/getdev.cgi?device=3", {"mod": 0, "enb": 0, "sec_enb": 0}),
        ("/getdevdata.cgi?device=3", {"flg": 0, "pac": 0, "itd": 0, "otd": 0, "iet": 0, "oet": 0}),
        (
            "/getdevdata.cgi?device=3&submeter=1",
            {"flg": 0, "pac": 0, "itd": 0, "otd": 0, "iet": 0, "oet": 0},
        ),
    ],
)
@pytest.mark.usefixtures("socket_enabled")
async def test_a_stick_without_meter_only_reads_zeros(path: str, expected: dict[str, Any]) -> None:
    assert await _get(BARE_CONFIG, path) == (200, expected)


@pytest.mark.usefixtures("socket_enabled")
async def test_a_meter_without_submeter() -> None:
    config = BARE_CONFIG | {"meter": True}

    _, identity = await _get(config, "/getdev.cgi?device=3")
    _, submeter = await _get(config, "/getdevdata.cgi?device=3&submeter=1")

    assert (identity["sn"], identity["sec_enb"]) == ("SIM-METER-001", 0)
    assert "sec_sn" not in identity
    assert not any(value for value in submeter.values())


@pytest.mark.parametrize(
    ("config", "path", "status"),
    [
        (CONFIG, "/getdev.cgi?device=5", 400),
        (CONFIG, "/getdev.cgi?device=", 400),
        (CONFIG, "/getdev.cgi?device=4", 404),
        (CONFIG, "/getdev.cgi?device=4&sn=OTHER", 404),
        (CONFIG, "/getdevdata.cgi", 400),
        (CONFIG, "/getdevdata.cgi?device=1", 400),
        (CONFIG, "/getdevdata.cgi?device=2", 404),
        (CONFIG, "/getdevdata.cgi?device=2&sn=OTHER", 404),
        (CONFIG, "/getdevdata.cgi?device=4&sn=OTHER", 404),
        (CONFIG, "/wlanget.cgi", 400),
        (CONFIG, "/wlanget.cgi?info=1", 400),
        (BARE_CONFIG, "/wlanget.cgi?info=2", 404),
        (CONFIG, "/setting.cgi", 404),
    ],
)
@pytest.mark.usefixtures("socket_enabled")
async def test_endpoint_errors(config: dict[str, Any], path: str, status: int) -> None:
    assert (await _get(config, path))[0] == status


@pytest.mark.usefixtures("socket_enabled")
async def test_endpoints_only_answer_get_requests() -> None:
    simulation = Simulation.from_json(CONFIG)
    async with TestClient(TestServer(create_app(lambda: simulation))) as client:
        assert (await client.post("/getdev.cgi", json={})).status == 405


@pytest.mark.usefixtures("socket_enabled")
async def test_the_served_simulation_can_change_while_running() -> None:
    simulations = [Simulation.from_json({}), Simulation.from_json(BARE_CONFIG)]
    async with TestClient(TestServer(create_app(lambda: simulations[0]))) as client:
        assert (await (await client.get("/getdev.cgi?device=2")).json())["num"] == 0
        del simulations[0]
        assert (await (await client.get("/getdev.cgi?device=2")).json())["num"] == 1


def test_tls_context_with_a_new_self_signed_certificate() -> None:
    assert isinstance(tls_context(None, None), ssl.SSLContext)


@pytest.mark.parametrize(
    ("arguments", "error"),
    [
        ((), "--port, --config"),
        (("--port", "8485"), "--config"),
        (("--config", "{config}"), "--port"),
        (("--port", "0", "--config", "{config}"), "--port must be between 1 and 65535"),
        (("--port", "8485", "--config", "{config}.missing"), "Invalid simulator configuration"),
        (("--port", "8485", "--config", "{invalid}"), "Invalid simulator configuration"),
        (
            (*SERVE, "--https", "--cert", "{config}"),
            "--cert and --key must be given together",
        ),
        (
            (*SERVE, "--https", "--key", "{config}"),
            "--cert and --key must be given together",
        ),
        (
            (*SERVE, "--cert", "{config}", "--key", "{config}"),
            "--cert and --key need --https",
        ),
        (
            (*SERVE, "--https", "--cert", "{config}", "--key", "{config}"),
            "Invalid certificate or key",
        ),
    ],
)
def test_cli_rejects_invalid_arguments(
    tmp_path: Path, arguments: tuple[str, ...], error: str
) -> None:
    config = tmp_path / "simulation.json"
    config.write_text("{}", encoding="utf-8")
    invalid = tmp_path / "invalid.json"
    invalid.write_text('{"inverters": [{"serial": "A"}]}', encoding="utf-8")

    result = subprocess.run(  # noqa: S603 - runs this repository's own script
        [
            sys.executable,
            str(SIMULATOR),
            *(argument.format(config=config, invalid=invalid) for argument in arguments),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert result.returncode != 0
    assert error in result.stderr


def _free_port() -> int:
    """Return a TCP port that is free on the loopback interface."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _fetch(url: str, context: ssl.SSLContext | None) -> Any:
    """Return the JSON a running simulator answers with, once it listens."""
    deadline = time.monotonic() + 30
    while True:
        try:
            with urllib.request.urlopen(url, timeout=5, context=context) as response:  # noqa: S310
                return json.loads(response.read())
        except URLError as err:
            if isinstance(err.reason, ssl.SSLError) or time.monotonic() > deadline:
                raise
            time.sleep(0.1)


@pytest.mark.parametrize("https", [False, True], ids=["http", "https"])
@pytest.mark.usefixtures("socket_enabled")
def test_cli_serves_the_configuration_and_its_changes(tmp_path: Path, https: bool) -> None:
    config = tmp_path / "simulation.json"
    _write(config, BARE_CONFIG, modified=0)
    port = _free_port()
    context = None
    if https:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    base = f"{'https' if https else 'http'}://127.0.0.1:{port}"
    process = subprocess.Popen(  # noqa: S603 - runs this repository's own script
        [sys.executable, str(SIMULATOR), "--port", str(port), "--config", str(config)]
        + (["--https"] if https else []),
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert _fetch(f"{base}/getdev.cgi", context)["psn"] == "SIM-STICK-001"
        assert _fetch(f"{base}/getdev.cgi?device=2", context)["num"] == 1

        _write(config, CONFIG, modified=1)
        assert _fetch(f"{base}/getdev.cgi", context)["psn"] == "STICK"
        assert _fetch(f"{base}/getdev.cgi?device=2", context)["num"] == 3

        if https:
            with pytest.raises(URLError) as failure:
                _fetch(f"{base}/getdev.cgi", ssl.create_default_context())
            assert isinstance(failure.value.reason, ssl.SSLCertVerificationError)
    finally:
        process.terminate()
        _, stderr = process.communicate(timeout=30)
    assert "Simulator configuration reloaded." in stderr
