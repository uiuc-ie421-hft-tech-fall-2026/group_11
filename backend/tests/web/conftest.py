"""Fixtures for the globe tests: Group 5's server (web/server.js) and a headless browser."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest

WEB = Path(__file__).resolve().parents[3] / "web"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class GlobeServer:
    def __init__(self, data_dir: Path, api_url: str | None = None) -> None:
        self.data_dir = data_dir
        self.port = _free_port()
        self.url = f"http://127.0.0.1:{self.port}/"
        env = os.environ | {
            "AIRCRAFT_JSON_DIR": str(data_dir),
            "DRIFT_JSONL": str(data_dir / "drift.jsonl"),
            "PORT": str(self.port),
            # never a real database API on this computer: a closed port unless a test gives one
            "API_URL": api_url or f"http://127.0.0.1:{_free_port()}",
        }
        env.pop("CESIUM_ION_TOKEN", None)  # the offline path is what CI can check
        self.proc = subprocess.Popen(
            ["node", "server.js"], cwd=WEB, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )  # fmt: skip
        deadline = time.monotonic() + 15
        while True:
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=0.5).close()
                return
            except OSError:
                if time.monotonic() > deadline or self.proc.poll() is not None:
                    self.stop()
                    raise RuntimeError("web/server.js did not start") from None
                time.sleep(0.1)

    def stop(self) -> None:
        self.proc.terminate()
        self.proc.wait(5)


def _need_web() -> None:
    if shutil.which("node") is None or not (WEB / "node_modules" / "cesium").exists():
        pytest.skip("needs node and `npm ci` in web/")


@pytest.fixture
def globe(tmp_path: Path) -> Iterator[GlobeServer]:
    _need_web()
    server = GlobeServer(tmp_path)
    yield server
    server.stop()


class FakeApi:
    """A stand-in for `adsbt api serve`: fixed JSON per path (query strings ignored)."""

    def __init__(self) -> None:
        self.routes: dict[str, tuple[int, object]] = {}
        self.requests: list[str] = []
        api = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 (http.server's name)
                api.requests.append(self.path)
                status, body = api.routes.get(
                    urlsplit(self.path).path, (404, {"detail": "not found"})
                )
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def fake_api() -> Iterator[FakeApi]:
    api = FakeApi()
    yield api
    api.stop()


@pytest.fixture
def globe_with_api(tmp_path: Path, fake_api: FakeApi) -> Iterator[tuple[GlobeServer, FakeApi]]:
    _need_web()
    server = GlobeServer(tmp_path, api_url=fake_api.url)
    yield server, fake_api
    server.stop()


@pytest.fixture(scope="session")
def browser() -> Iterator[object]:
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        args = ["--use-gl=swiftshader", "--enable-unsafe-swiftshader"]
        try:
            b = p.chromium.launch(args=args)
        except Exception:
            exe = os.environ.get("ADSBT_CHROMIUM", "/opt/pw-browsers/chromium")
            if not Path(exe).exists():
                pytest.skip("no Chromium for Playwright (uv run playwright install chromium)")
            b = p.chromium.launch(args=args, executable_path=exe)
        yield b
        b.close()
