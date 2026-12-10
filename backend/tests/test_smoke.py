from typer.testing import CliRunner

from adsb_trust import __version__
from adsb_trust.cli import app


def test_version() -> None:
    result = CliRunner().invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_help_lists_commands() -> None:
    result = CliRunner().invoke(app, ["--help"])
    assert result.exit_code == 0
    for cmd in ("convert", "schema", "mock-verdicts"):
        assert cmd in result.output
