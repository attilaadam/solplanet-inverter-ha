"""Processes and clients the end-to-end tests drive.

Everything here is synchronous: Playwright's sync API owns the main thread's
event loop, so Home Assistant is reached with blocking HTTP calls and its
WebSocket API from a worker thread.
"""

from __future__ import annotations

import asyncio
import json
import secrets
import socket
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from aiohttp import ClientSession

REPOSITORY = Path(__file__).resolve().parents[1]
REQUEST_TIMEOUT = 30


def free_port() -> int:
    """Return a TCP port that is free on the loopback interface right now."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def wait_for[T](check: Callable[[], T | None], *, timeout: float = 30, what: str) -> T:
    """Poll until ``check`` returns something truthy and return it."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if result := check():
            return result
        time.sleep(0.25)
    raise AssertionError(f"Timed out after {timeout:.0f} s waiting for {what}")


def request_json(
    url: str,
    *,
    method: str = "GET",
    json_data: dict[str, Any] | None = None,
    form_data: dict[str, str] | None = None,
    token: str | None = None,
) -> Any:
    """Send one HTTP request to a local test server and return its JSON answer."""
    if not url.startswith("http://127.0.0.1:"):
        raise ValueError("End-to-end requests must stay on the loopback interface")
    headers = {}
    body = None
    if json_data is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(json_data).encode()
    elif form_data is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        body = urlencode(form_data).encode()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(url, data=body, method=method, headers=headers)
    with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
        return json.loads(response.read())


def _stop(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=20)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


class Simulator:
    """An inverter simulator that can swap its inverters by restarting."""

    def __init__(self, config_dir: Path) -> None:
        """Reserve a port; call ``restart`` to start serving."""
        self.port = free_port()
        self._config_dir = config_dir
        self._process: subprocess.Popen[bytes] | None = None

    def restart(self, config: dict[str, Any]) -> None:
        """Serve the given configuration on the same port as before."""
        self.stop()
        path = self._config_dir / "simulation.json"
        path.write_text(json.dumps(config), encoding="utf-8")
        self._process = subprocess.Popen(
            [
                sys.executable,
                str(REPOSITORY / "scripts" / "inverter_simulator.py"),
                "--port",
                str(self.port),
                "--config",
                str(path),
            ]
        )
        wait_for(self._is_serving, timeout=10, what="the inverter simulator to start")

    def stop(self) -> None:
        """Stop serving, as when the inverter loses power."""
        if self._process is not None:
            _stop(self._process)
            self._process = None

    def _is_serving(self) -> bool:
        if self._process is None or self._process.poll() is not None:
            raise AssertionError("The inverter simulator exited during startup")
        try:
            request_json(f"http://127.0.0.1:{self.port}/getdev.cgi?device=2")
        except URLError:
            return False
        return True


@dataclass
class HomeAssistant:
    """A disposable, onboarded Home Assistant with this integration mounted."""

    base_url: str
    tokens: dict[str, Any] = field(repr=False)
    _process: subprocess.Popen[bytes] = field(repr=False)
    _next_command_id: int = 0

    @classmethod
    def start(cls, config_dir: Path) -> HomeAssistant:
        """Start Home Assistant in ``config_dir`` and complete its onboarding."""
        port = free_port()
        base_url = f"http://127.0.0.1:{port}"
        (config_dir / "custom_components").symlink_to(
            REPOSITORY / "custom_components", target_is_directory=True
        )
        (config_dir / "configuration.yaml").write_text(
            "homeassistant:\n  name: Solplanet E2E\n  time_zone: UTC\n"
            "frontend:\ndiagnostics:\n"
            f"http:\n  server_port: {port}\n  ip_ban_enabled: false\n",
            encoding="utf-8",
        )
        log_path = config_dir / "home-assistant.log"
        with log_path.open("wb") as log:
            process = subprocess.Popen(
                [sys.executable, "-m", "homeassistant", "-c", str(config_dir)],
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        try:
            wait_for(
                lambda: cls._is_serving(base_url, process, log_path),
                timeout=180,
                what=f"Home Assistant to start; see {log_path}",
            )
            home_assistant = cls(base_url, cls._onboard(base_url), process)
            wait_for(
                home_assistant._is_ready,
                timeout=300,
                what=f"Home Assistant to set up its integrations; see {log_path}",
            )
            return home_assistant
        except BaseException:
            _stop(process)
            raise

    @staticmethod
    def _is_serving(base_url: str, process: subprocess.Popen[bytes], log_path: Path) -> bool:
        if process.poll() is not None:
            raise AssertionError(f"Home Assistant exited during startup; see {log_path}")
        try:
            request_json(f"{base_url}/api/onboarding")
        except URLError, TimeoutError:
            return False
        return True

    @staticmethod
    def _onboard(base_url: str) -> dict[str, Any]:
        """Create the owner account, finish onboarding and return its tokens."""
        client_id = f"{base_url}/"
        user = request_json(
            f"{base_url}/api/onboarding/users",
            method="POST",
            json_data={
                "name": "E2E Admin",
                "username": "e2e-admin",
                "password": secrets.token_urlsafe(24),
                "client_id": client_id,
                "language": "en",
            },
        )
        tokens: dict[str, Any] = request_json(
            f"{base_url}/auth/token",
            method="POST",
            form_data={
                "grant_type": "authorization_code",
                "code": user["auth_code"],
                "client_id": client_id,
            },
        )
        for step, payload in (
            ("core_config", {}),
            ("analytics", {}),
            ("integration", {"client_id": client_id, "redirect_uri": client_id}),
        ):
            request_json(
                f"{base_url}/api/onboarding/{step}",
                method="POST",
                json_data=payload,
                token=tokens["access_token"],
            )
        return tokens | {"hassUrl": base_url, "clientId": client_id}

    def _is_ready(self) -> bool:
        """Return whether the frontend can load.

        Onboarding adds integrations, and a new Python environment installs their
        requirements first. Until then listing the services fails, and the frontend
        with it.
        """
        entries = self.get("/api/config/config_entries/entry")
        if any(entry["state"] in ("not_loaded", "setup_in_progress") for entry in entries):
            return False
        try:
            self.command("get_services")
        except AssertionError:
            return False
        return True

    def stop(self) -> None:
        """Shut Home Assistant down."""
        _stop(self._process)

    def frontend_tokens(self) -> str:
        """Return the tokens as the frontend keeps them in its local storage."""
        expires = (time.time() + self.tokens["expires_in"]) * 1000
        return json.dumps(self.tokens | {"expires": expires})

    def get(self, path: str) -> Any:
        """Call a REST endpoint as the owner."""
        return request_json(self.base_url + path, token=self.tokens["access_token"])

    def post(self, path: str, data: dict[str, Any]) -> Any:
        """Post JSON to a REST endpoint as the owner."""
        return request_json(
            self.base_url + path,
            method="POST",
            json_data=data,
            token=self.tokens["access_token"],
        )

    def command(self, command_type: str, **data: Any) -> Any:
        """Send one WebSocket command as the owner and return its result."""
        self._next_command_id += 1
        message = {"id": self._next_command_id, "type": command_type, **data}
        with ThreadPoolExecutor(max_workers=1) as worker:
            return worker.submit(asyncio.run, self._send(message)).result(REQUEST_TIMEOUT)

    async def _send(self, message: dict[str, Any]) -> Any:
        url = self.base_url.replace("http://", "ws://") + "/api/websocket"
        async with ClientSession() as session, session.ws_connect(url) as websocket:
            assert (await websocket.receive_json())["type"] == "auth_required"
            await websocket.send_json({"type": "auth", "access_token": self.tokens["access_token"]})
            assert (await websocket.receive_json())["type"] == "auth_ok"
            await websocket.send_json(message)
            while True:
                response = await websocket.receive_json()
                if response.get("id") == message["id"]:
                    assert response["success"], response
                    return response["result"]
