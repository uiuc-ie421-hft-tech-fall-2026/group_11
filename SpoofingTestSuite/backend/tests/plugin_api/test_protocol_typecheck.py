"""Phase 1 success criterion 3: the type checker accepts a detector and rejects a broken one."""

import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
BACKEND = HERE.parents[1]


def mypy(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "mypy", "--strict", "--no-incremental", str(path)],
        capture_output=True,
        text=True,
        cwd=BACKEND,
    )


@pytest.mark.slow
@pytest.mark.parametrize(
    "path", [BACKEND / "examples/minimal_detector.py", HERE / "typecheck_cases/good_detector.py"]
)
def test_good_detectors_pass(path: Path) -> None:
    result = mypy(path)
    assert result.returncode == 0, result.stdout


@pytest.mark.slow
def test_bad_detector_fails() -> None:
    result = mypy(HERE / "typecheck_cases/bad_detector.py")
    assert result.returncode == 1
    assert "Detector" in result.stdout


def test_runtime_protocol_check() -> None:
    sys.path.insert(0, str(BACKEND / "examples"))
    try:
        from minimal_detector import MinimalDetector  # type: ignore[import-not-found]
    finally:
        sys.path.pop(0)
    from spoof_suite.plugin_api import Detector

    assert isinstance(MinimalDetector(), Detector)
    assert not isinstance(object(), Detector)
