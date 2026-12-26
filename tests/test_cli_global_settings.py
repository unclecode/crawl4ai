import pytest
from click.testing import CliRunner

from crawl4ai import cli as cli_module


@pytest.mark.parametrize(
    "browser_file, args, headless, user_agent_mode",
    [
        (None, [], False, "random"),
        (None, ["-b", "headless=true"], True, "random"),
        ("headless: true\n", [], True, "random"),
        ('{"type": "BrowserConfig", "params": {"headless": true}}', [], True, "random"),
    ],
)
def test_global_browser_settings(monkeypatch, tmp_path, browser_file, args, headless, user_agent_mode):
    seen = []

    async def fake_run_crawler(url, browser_cfg, crawler_cfg, verbose):
        seen.append(browser_cfg)
        raise SystemExit(0)

    monkeypatch.setattr(cli_module, "run_crawler", fake_run_crawler)
    monkeypatch.setattr(
        cli_module,
        "get_global_config",
        lambda: {"BROWSER_HEADLESS": False, "USER_AGENT_MODE": "random"},
    )
    if browser_file:
        path = tmp_path / "browser.yml"
        path.write_text(browser_file)
        args = ["-B", str(path), *args]

    CliRunner().invoke(cli_module.cli, ["crawl", "https://example.com", *args])

    assert seen[0].headless is headless
    assert seen[0].user_agent_mode == user_agent_mode
