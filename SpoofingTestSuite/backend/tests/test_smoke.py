from typer.testing import CliRunner

from spoof_suite import __version__
from spoof_suite.cli import app


def test_version() -> None:
    result = CliRunner().invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_help_lists_commands() -> None:
    result = CliRunner().invoke(app, ["--help"])
    assert result.exit_code == 0
    for cmd in ("mock-verdicts", "synth", "inject", "suite", "leakage-probe", "schema"):
        assert cmd in result.output


def test_schema_check_and_export(tmp_path) -> None:  # type: ignore[no-untyped-def]
    runner = CliRunner()
    assert runner.invoke(app, ["schema", "check"]).exit_code == 0
    assert runner.invoke(app, ["schema", "check", "--out", str(tmp_path)]).exit_code == 1
    assert runner.invoke(app, ["schema", "export", "--out", str(tmp_path)]).exit_code == 0
    assert runner.invoke(app, ["schema", "check", "--out", str(tmp_path)]).exit_code == 0
