"""Fixtures for the globe tests: Group 5's server (web/server.js) and a headless browser."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[3] / "web"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class GlobeServer:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.port = _free_port()
        self.url = f"http://127.0.0.1:{self.port}/"
        env = os.environ | {
            "AIRCRAFT_JSON_DIR": str(data_dir),
            "DRIFT_JSONL": str(data_dir / "drift.jsonl"),
            "PORT": str(self.port),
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


@pytest.fixture
def globe(tmp_path: Path) -> Iterator[GlobeServer]:
    if shutil.which("node") is None or not (WEB / "node_modules" / "cesium").exists():
        pytest.skip("needs node and `npm ci` in web/")
    server = GlobeServer(tmp_path)
    yield server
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
