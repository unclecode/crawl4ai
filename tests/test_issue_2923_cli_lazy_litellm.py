"""Regression tests for issue #2923: lazy-import litellm in crawl4ai.cli."""

import asyncio
import subprocess
import sys
import types

from crawl4ai.cli import stream_llm_response


def _run_with_litellm_blocked(snippet: str) -> subprocess.CompletedProcess:
    code = (
        "import sys\n"
        "class _BlockLitellm:\n"
        "    def find_spec(self, fullname, path, target=None):\n"
        "        if fullname == 'litellm' or fullname.startswith('litellm.'):\n"
        "            raise AssertionError(f'Unexpected import of {fullname}')\n"
        "sys.meta_path.insert(0, _BlockLitellm())\n"
        f"{snippet}\n"
        "assert 'litellm' not in sys.modules, 'litellm should not be imported'\n"
    )
    return subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )


def test_importing_cli_does_not_import_litellm():
    result = _run_with_litellm_blocked("import crawl4ai.cli")
    assert result.returncode == 0, result.stderr


def test_offline_cli_commands_do_not_import_litellm(tmp_path):
    snippet = f"""
import os
os.environ['HOME'] = {str(tmp_path)!r}
from click.testing import CliRunner
from crawl4ai.cli import cli

runner = CliRunner()
for args in (['--help'], ['config', 'list'], ['profiles', '--help'], ['cdp', '--help']):
    res = runner.invoke(cli, args)
    assert res.exit_code == 0, f'{{args}} failed: {{res.output}}'
"""
    result = _run_with_litellm_blocked(snippet)
    assert result.returncode == 0, result.stderr


def test_stream_llm_response_lazily_imports_litellm(monkeypatch, capsys):
    captured = {}

    def fake_completion(**kwargs):
        captured.update(kwargs)
        return [
            {"choices": [{"delta": {"content": "Hello "}}]},
            {"choices": [{"delta": {}}]},
            {"choices": [{"delta": {"content": "world"}}]},
        ]

    fake_litellm = types.SimpleNamespace(completion=fake_completion)
    monkeypatch.setitem(sys.modules, "litellm", fake_litellm)

    asyncio.run(
        stream_llm_response(
            url="https://example.com",
            markdown="# Example",
            query="What is this?",
            provider="openai/gpt-4o-mini",
            token="test-token",
        )
    )

    assert captured["model"] == "openai/gpt-4o-mini"
    assert captured["api_key"] == "test-token"
    assert captured["stream"] is True
    assert len(captured["messages"]) == 2
    assert "https://example.com" in captured["messages"][0]["content"]
    assert "What is this?" in captured["messages"][1]["content"]
    assert capsys.readouterr().out == "Hello world\n"
