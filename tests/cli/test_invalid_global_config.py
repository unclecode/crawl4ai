"""A broken ~/.crawl4ai/global.yml gives a readable error, not a traceback (#2936)."""
from pathlib import Path

import click
import pytest
from click.testing import CliRunner

from crawl4ai.cli import cli

INVALID = {
    "invalid yaml": b"VERBOSE: [true\n",
    "list": b"- a\n- b\n",
    "scalar": b"hello\n",
    "undecodable": b"VERBOSE: \x81\n",
}
COMMANDS = {
    "config list": ["config", "list"],
    "config get": ["config", "get", "VERBOSE"],
    "config set": ["config", "set", "VERBOSE", "true"],
    "crawl": ["crawl", "http://127.0.0.1:9/", "-o", "markdown"],
    "cloud": ["cloud", "profiles", "list"],
}


@pytest.fixture
def config_file(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    path = tmp_path / ".crawl4ai" / "global.yml"
    path.parent.mkdir()
    return path


@pytest.mark.parametrize("content", INVALID.values(), ids=INVALID.keys())
@pytest.mark.parametrize("args", COMMANDS.values(), ids=COMMANDS.keys())
def test_invalid_file_is_reported(config_file, args, content):
    config_file.write_bytes(content)

    result = CliRunner().invoke(cli, args)

    # Click turns a ClickException into SystemExit; anything else is a traceback
    assert isinstance(result.exception, SystemExit), repr(result.exception)
    assert result.exit_code == click.ClickException.exit_code
    lines = [line for line in result.output.splitlines() if "Failed to read" in line]
    assert len(lines) == 1, result.output
    assert lines[0].startswith(f"Error: Failed to read config file {config_file}: ")
    assert result.output.endswith(lines[0] + "\n")
    assert config_file.read_bytes() == content


@pytest.mark.parametrize(
    "content",
    [None, "", "# only a comment\n", "[]\n", "false\n"],
    ids=["missing", "empty", "comment", "empty list", "false"],
)
def test_file_without_settings_uses_defaults(config_file, content):
    if content is not None:
        config_file.write_text(content, encoding="utf-8")

    result = CliRunner().invoke(cli, ["config", "get", "VERBOSE"])

    assert result.exit_code == 0, result.output
    assert "VERBOSE = False" in result.output


def test_valid_file_is_read_and_updated(config_file):
    config_file.write_text("VERBOSE: true\n", encoding="utf-8")
    runner = CliRunner()

    assert "VERBOSE = True" in runner.invoke(cli, ["config", "get", "VERBOSE"]).output
    assert runner.invoke(cli, ["config", "set", "VERBOSE", "false"]).exit_code == 0
    assert "VERBOSE = False" in runner.invoke(cli, ["config", "get", "VERBOSE"]).output
