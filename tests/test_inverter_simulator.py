"""Tests for the simulator of the local API used for manual and end-to-end testing."""

from __future__ import annotations

import json
import os
import socket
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
    Inverter,
    Simulation,
    SimulationFile,
    create_app,
)

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
SIMULATOR = SCRIPTS / "inverter_simulator.py"
INV_INFO = {"isn": "INV", "model": "Inverter", "msw": "V1 "}
INV_DATA = {"flg": 1, "pac": 2040, "vac": [2301]}
ASLEEP = {"info": {"isn": "ASLEEP"}, "data": {"flg": 255, "pac": 4294967295}}
CONFIG = {"inverters": [{"info": INV_INFO, "data": INV_DATA}, ASLEEP]}
SERVE = ("--port", "8485", "--config", "{config}")
BARE_CONFIG = {"inverters": [{"info": {"isn": "INV"}, "data": {}}]}


def test_simulation_from_json() -> None:
    simulation = Simulation.from_json(CONFIG)

    assert simulation.inverters == (
        Inverter(INV_INFO, INV_DATA),
        Inverter({"isn": "ASLEEP"}, {"flg": 255, "pac": 4294967295}),
    )
    assert simulation.inverter("ASLEEP") == simulation.inverters[1]
    assert simulation.inverter("OTHER") is None


def test_empty_simulation_is_an_address_without_inverters() -> None:
    simulation = Simulation.from_json({})

    assert simulation == Simulation()
    assert not simulation.inverters


@pytest.mark.parametrize(
    ("config", "error"),
    [
        ([], "JSON object"),
        ({"meter": True}, "Unknown configuration fields: meter"),
        ({"inverters": {}}, "list of JSON objects"),
        ({"inverters": ["INV"]}, "list of JSON objects"),
        ({"inverters": [{"info": [], "data": {}}]}, "info and data must be JSON objects"),
        ({"inverters": [{"info": {"isn": "A"}, "data": None}]}, "info and data must be JSON"),
        ({"inverters": [{"info": {}, "data": {}}]}, "non-empty isn"),
        ({"inverters": [{"info": {"isn": " "}, "data": {}}]}, "non-empty isn"),
        ({"inverters": [{"info": {"isn": 5}, "data": {}}]}, "non-empty isn"),
        ({"inverters": [BARE_CONFIG["inverters"][0]] * 2}, "serial numbers must be unique"),
    ],
)
def test_invalid_configuration(config: object, error: str) -> None:
    with pytest.raises(ValueError, match=error):
        Simulation.from_json(config)


@pytest.mark.parametrize(
    "config",
    [
        {"inverters": [{"info": {"isn": "A"}}]},
        {"inverters": [{"info": {"isn": "A"}, "data": {}, "sleeping": True}]},
    ],
)
def test_unknown_and_missing_inverter_fields_are_rejected(config: object) -> None:
    with pytest.raises(TypeError):
        Simulation.from_json(config)


def test_example_configuration_is_valid() -> None:
    config = json.loads((SCRIPTS / "inverter_simulator.example.json").read_text(encoding="utf-8"))

    simulation = Simulation.from_json(config)

    assert len(simulation.inverters) > 1
    assert all(inverter.data for inverter in simulation.inverters)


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

    assert simulation() is simulation()
    assert not capsys.readouterr().err


@pytest.mark.parametrize("content", ["not json", '{"meter": true}', '{"inverters": [{}]}'])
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


@pytest.mark.parametrize("content", [None, "not json", '{"meter": 1}', '{"inverters": [{"x": 1}]}'])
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


@pytest.mark.usefixtures("socket_enabled")
async def test_the_inverter_list_is_the_info_of_every_inverter() -> None:
    assert await _get(CONFIG, "/getdev.cgi?device=2") == (
        200,
        {"num": 2, "inv": [INV_INFO, {"isn": "ASLEEP"}]},
    )


@pytest.mark.parametrize(("serial", "data"), [("INV", INV_DATA), ("ASLEEP", ASLEEP["data"])])
@pytest.mark.usefixtures("socket_enabled")
async def test_the_telemetry_of_an_inverter_is_its_data(serial: str, data: dict[str, Any]) -> None:
    assert await _get(CONFIG, f"/getdevdata.cgi?device=2&sn={serial}") == (200, data)


@pytest.mark.parametrize(
    ("path", "status"),
    [
        ("/getdev.cgi", 400),
        ("/getdev.cgi?device=1", 400),
        ("/getdevdata.cgi?sn=INV", 400),
        ("/getdevdata.cgi?device=1&sn=INV", 400),
        ("/getdevdata.cgi?device=2", 404),
        ("/setting.cgi", 404),
    ],
)
@pytest.mark.usefixtures("socket_enabled")
async def test_endpoint_errors(path: str, status: int) -> None:
    assert (await _get(CONFIG, path))[0] == status


@pytest.mark.usefixtures("socket_enabled")
async def test_every_request_is_printed_with_its_method_and_endpoint(
    capsys: pytest.CaptureFixture[str],
) -> None:
    await _get(CONFIG, "/getdevdata.cgi?device=2&sn=INV")
    await _get(CONFIG, "/setting.cgi")

    assert capsys.readouterr().err.splitlines() == [
        "GET /getdevdata.cgi?device=2&sn=INV",
        "GET /setting.cgi",
    ]


@pytest.mark.usefixtures("socket_enabled")
async def test_endpoints_only_answer_get_requests() -> None:
    simulation = Simulation.from_json(CONFIG)
    async with TestClient(TestServer(create_app(lambda: simulation))) as client:
        assert (await client.post("/getdev.cgi?device=2", json={})).status == 405


@pytest.mark.usefixtures("socket_enabled")
async def test_the_served_simulation_can_change_while_running() -> None:
    simulations = [Simulation.from_json({}), Simulation.from_json(BARE_CONFIG)]
    async with TestClient(TestServer(create_app(lambda: simulations[0]))) as client:
        assert (await (await client.get("/getdev.cgi?device=2")).json())["num"] == 0
        del simulations[0]
        assert (await (await client.get("/getdev.cgi?device=2")).json())["num"] == 1


@pytest.mark.parametrize(
    ("arguments", "error"),
    [
        ((), "--port, --config"),
        (("--port", "8485"), "--config"),
        (("--config", "{config}"), "--port"),
        (("--port", "0", "--config", "{config}"), "--port must be between 1 and 65535"),
        (("--port", "8485", "--config", "{config}.missing"), "Invalid simulator configuration"),
        (("--port", "8485", "--config", "{invalid}"), "Invalid simulator configuration"),
    ],
)
def test_cli_rejects_invalid_arguments(
    tmp_path: Path, arguments: tuple[str, ...], error: str
) -> None:
    config = tmp_path / "simulation.json"
    config.write_text("{}", encoding="utf-8")
    invalid = tmp_path / "invalid.json"
    invalid.write_text('{"inverters": [{"info": {}}]}', encoding="utf-8")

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


def _fetch(url: str) -> Any:
    """Return the JSON a running simulator answers with, once it listens."""
    deadline = time.monotonic() + 30
    while True:
        try:
            with urllib.request.urlopen(url, timeout=5) as response:  # noqa: S310 - the simulator on the loopback interface
                return json.loads(response.read())
        except URLError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.1)


@pytest.mark.usefixtures("socket_enabled")
def test_cli_serves_the_configuration_and_its_changes(tmp_path: Path) -> None:
    config = tmp_path / "simulation.json"
    _write(config, BARE_CONFIG, modified=0)
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    process = subprocess.Popen(  # noqa: S603 - runs this repository's own script
        [sys.executable, str(SIMULATOR), "--port", str(port), "--config", str(config)],
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert _fetch(f"{base}/getdev.cgi?device=2")["num"] == 1

        _write(config, CONFIG, modified=1)
        assert _fetch(f"{base}/getdev.cgi?device=2")["num"] == 2
    finally:
        process.terminate()
        _, stderr = process.communicate(timeout=30)
    assert stderr.count("GET /getdev.cgi?device=2\n") == 2
