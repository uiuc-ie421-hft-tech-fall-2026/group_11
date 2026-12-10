import json
from collections import Counter
from pathlib import Path

from pydantic import TypeAdapter
from typer.testing import CliRunner

from spoof_suite.cli import app
from spoof_suite.plugin_api import Detector, validate_meta, validate_verdict
from spoof_suite.plugin_api.mock import MockDetector
from spoof_suite.verdict import Verdict

FIXTURE = "verdicts/hesperus_testtxt.mock.verdicts.jsonl"


def test_mock_is_a_detector() -> None:
    assert isinstance(MockDetector(), Detector)
    validate_meta(MockDetector.meta)


def test_cli_deterministic_and_seed_sensitive(
    fixtures_dir: Path, main_fixtures_dir: Path, tmp_path: Path
) -> None:
    rec = str(main_fixtures_dir / "recordings/hesperus_testtxt")
    runner = CliRunner()
    for name, seed in (("a", "0"), ("b", "0"), ("c", "1")):
        r = runner.invoke(
            app, ["mock-verdicts", rec, "--out", str(tmp_path / name), "--seed", seed]
        )
        assert r.exit_code == 0, r.output
    assert (tmp_path / "a").read_bytes() == (tmp_path / "b").read_bytes()
    assert (tmp_path / "a").read_bytes() != (tmp_path / "c").read_bytes()
    assert (tmp_path / "a").read_bytes() == (fixtures_dir / FIXTURE).read_bytes()


def test_committed_stream_matches_schema(fixtures_dir: Path) -> None:
    adapter = TypeAdapter(Verdict)
    statuses: Counter[str] = Counter()
    codes: Counter[str] = Counter()
    for line in (fixtures_dir / FIXTURE).read_text().splitlines():
        v = adapter.validate_json(line)
        validate_verdict(v, MockDetector.meta)
        statuses[v.status] += 1
        codes.update(r.code for r in v.reasons)
        assert json.loads(line)["detector"] == "mock"
    assert set(statuses) == {"ok", "warming", "na", "error"}
    assert set(codes) == set(MockDetector.meta.reason_codes)
