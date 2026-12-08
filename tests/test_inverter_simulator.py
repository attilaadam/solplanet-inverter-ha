"""Tests for the inverter simulator used for manual and end-to-end testing."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from aiohttp.test_utils import TestClient, TestServer

from scripts.inverter_simulator import Simulation, create_app

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
CONFIG = {
    "inverters": [
        {"serial": "INV", "model": "Inverter"},
        {"serial": "INV2", "model": "Second inverter"},
    ]
}


def test_simulation_from_json() -> None:
    simulation = Simulation.from_json(CONFIG)

    assert [inverter.serial for inverter in simulation.inverters] == ["INV", "INV2"]
    assert simulation.position("INV2") == 1
    assert simulation.position("OTHER") is None


def test_empty_simulation() -> None:
    assert not Simulation.from_json({}).inverters


@pytest.mark.parametrize(
    ("config", "error"),
    [
        ([], "JSON object"),
        ({"batteries": {}}, "Unknown configuration fields: batteries"),
        ({"inverters": {}}, "list of JSON objects"),
        ({"inverters": ["INV"]}, "list of JSON objects"),
        ({"inverters": [{"serial": "A", "model": " "}]}, "non-empty strings"),
        ({"inverters": [{"serial": 5, "model": "Inverter"}]}, "non-empty strings"),
        (
            {"inverters": [{"serial": "A", "model": "One"}, {"serial": "A", "model": "Two"}]},
            "serial numbers must be unique",
        ),
    ],
)
def test_invalid_configuration(config: object, error: str) -> None:
    with pytest.raises(ValueError, match=error):
        Simulation.from_json(config)


def test_example_configuration_has_the_one_inverter_the_integration_supports() -> None:
    config = json.loads((SCRIPTS / "inverter_simulator.example.json").read_text(encoding="utf-8"))

    assert len(Simulation.from_json(config).inverters) == 1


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
    invalid.write_text('{"inverters": [{"serial": "A"}]}', encoding="utf-8")

    result = subprocess.run(  # noqa: S603 - runs this repository's own script
        [
            sys.executable,
            str(SCRIPTS / "inverter_simulator.py"),
            *(argument.format(config=config, invalid=invalid) for argument in arguments),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert result.returncode != 0
    assert error in result.stderr


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/getdev.cgi?device=2", {"num": 2}),
        ("/getdevdata.cgi?device=2&sn=INV", {"pac": 2040}),
        ("/getdevdata.cgi?device=2&sn=INV2", {"pac": 2240}),
    ],
)
@pytest.mark.usefixtures("socket_enabled")
async def test_endpoints(path: str, expected: dict[str, Any]) -> None:
    async with TestClient(TestServer(create_app(Simulation.from_json(CONFIG)))) as client:
        response = await client.get(path)
        assert response.status == 200
        assert expected.items() <= (await response.json()).items()


@pytest.mark.parametrize(
    ("path", "status"),
    [
        ("/getdev.cgi", 400),
        ("/getdev.cgi?device=3", 400),
        ("/getdevdata.cgi?device=2&sn=OTHER", 404),
        ("/getdevdata.cgi?device=4&sn=INV", 400),
        ("/getdevdata.cgi", 400),
    ],
)
@pytest.mark.usefixtures("socket_enabled")
async def test_endpoint_errors(path: str, status: int) -> None:
    async with TestClient(TestServer(create_app(Simulation.from_json(CONFIG)))) as client:
        assert (await client.get(path)).status == status
